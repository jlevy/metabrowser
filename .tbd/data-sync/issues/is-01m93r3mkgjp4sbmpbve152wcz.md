---
type: is
id: is-01m93r3mkgjp4sbmpbve152wcz
title: Suspend nested agent transcripts when an enclosing activity closes
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pjebbdjyfg2fv2wbjgh4k
hold: null
hold_until: null
created_at: 2026-12-05T18:40:20.078Z
updated_at: 2026-12-05T18:40:51.929Z
started_at: 2026-12-05T18:40:51.928Z
---
Closing an outer Conversation activity disclosure leaves an already expanded child transcript following in the background. Suspend child reads and watches while any enclosing disclosure is closed. Retain nested open state and resume at the saved cursor when the activity is reopened. Pin with the existing Chrome conversation fixture.
