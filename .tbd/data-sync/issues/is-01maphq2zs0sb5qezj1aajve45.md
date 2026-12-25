---
type: is
id: is-01maphq2zs0sb5qezj1aajve45
title: Record post-race structural review policy in dev-workflow and AGENTS.md
kind: task
status: closed
priority: 1
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1225
    at: 2026-12-25T12:12:38.854Z
delegate: antigravity-9c04149d@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01mapj8g0jjqa6xpvn254gjr8d
hold: null
hold_until: null
review: null
created_at: 2026-12-25T12:09:53.400Z
updated_at: 2026-12-25T12:43:16.532Z
started_at: 2026-12-25T12:10:07.679Z
closed_at: 2026-12-25T12:43:16.532Z
close_reason: "Merged PR #1225 onto main at d38d7acc53c0a54311e7bb535a5ae3eb6f542932 (Review A addressed, CI/ci-ok green)"
resolution: null
duplicate_of: null
---
Add a concise, first-principles policy under Correct by Construction in docs/dev-workflow.md (with a pointer in AGENTS.md) requiring a post-fix structural review after any concurrency, ordering, or timing race fix so the underlying class is closed at the mechanism or contract level rather than left at a point guard.
