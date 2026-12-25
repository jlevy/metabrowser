---
type: is
id: is-01maphq2zs0sb5qezj1aajve45
title: Record post-race structural review policy in dev-workflow and AGENTS.md
kind: task
status: in_progress
priority: 1
version: 2
delegate: antigravity-9c04149d@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-25T12:09:53.400Z
updated_at: 2026-12-25T12:10:07.681Z
started_at: 2026-12-25T12:10:07.679Z
---
Add a concise, first-principles policy under Correct by Construction in docs/dev-workflow.md (with a pointer in AGENTS.md) requiring a post-fix structural review after any concurrency, ordering, or timing race fix so the underlying class is closed at the mechanism or contract level rather than left at a point guard.
