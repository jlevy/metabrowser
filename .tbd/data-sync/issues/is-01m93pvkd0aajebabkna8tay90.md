---
type: is
id: is-01m93pvkd0aajebabkna8tay90
title: Apply one authorization boundary to Codex SQLite stores
kind: bug
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1071
    at: 2026-12-05T18:34:13.250Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
hold: null
hold_until: null
review: null
created_at: 2026-12-05T18:18:28.127Z
updated_at: 2026-12-05T18:45:19.744Z
started_at: 2026-12-05T18:18:58.115Z
closed_at: 2026-12-05T18:45:19.742Z
close_reason: "Implemented and pushed on #1071 at 2677518b0. Mocked connect refusal and ordinary WAL read fixtures passed in the exact integration. Review qualification remains tracked in mb-0vpi."
resolution: null
duplicate_of: null
---
The provider review found uneven authorization of Codex SQLite companions. Consolidate the existing live read-only SQLite path checks so catalog, indexed conversation, and history readers reject unauthorized or indirect companions before any SQLite open. Verify with connector mocks and ordinary in-scope WAL reads.
