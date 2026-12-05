---
type: is
id: is-01m92dmycqq5yvdare6nrhxdxv
title: Audit retired Metabrowser worktrees and move temporary build space off the system disk
kind: chore
status: in_progress
priority: 2
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-05T06:18:18.389Z
updated_at: 2026-12-05T06:18:19.467Z
started_at: 2026-12-05T06:18:19.466Z
---
Separate active work, unique evidence and app state from verified regenerable artifacts. Use the mounted external scratch volume for new temporary build and test work. Record exact recovery and preservation separately and keep destructive cleanup reversible.
