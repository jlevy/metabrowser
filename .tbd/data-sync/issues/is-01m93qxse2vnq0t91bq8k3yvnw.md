---
type: is
id: is-01m93qxse2vnq0t91bq8k3yvnw
title: Reconcile archive and stack-view reference wording found in review
kind: task
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pjebbdjyfg2fv2wbjgh4k
hold: null
hold_until: null
created_at: 2026-12-05T18:37:08.406Z
updated_at: 2026-12-05T18:42:17.798Z
started_at: 2026-12-05T18:42:17.797Z
---
The Agents reference still describes zstd as entirely unreadable, though historical usage supports bounded archive reads. Preserve the distinction from Conversation sourcing indexed events. The stack page golden introduction also still describes the removed bodyInColumn output. Update both descriptions to match their covered behavior.
