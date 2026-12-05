---
type: is
id: is-01m93pvkd0aajebabkna8tay90
title: Apply one authorization boundary to Codex SQLite stores
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
created_at: 2026-12-05T18:18:28.127Z
updated_at: 2026-12-05T18:18:28.127Z
---
The provider review found uneven authorization of Codex SQLite companions. Consolidate the existing live read-only SQLite path checks so catalog, indexed conversation, and history readers reject unauthorized or indirect companions before any SQLite open. Verify with connector mocks and ordinary in-scope WAL reads.
