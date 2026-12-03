---
type: is
id: is-01m8cz8j6sf5x8vy24fnpwv75b
title: Prevent background Commit preparation from leaking a replay spool on abrupt exit
kind: bug
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/898
    at: 2026-11-26T22:37:16.016Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8cygycfcqc68hze2j13qhc7
hold: null
hold_until: null
review: null
created_at: 2026-11-26T22:22:49.560Z
updated_at: 2026-12-03T08:02:21.972Z
started_at: 2026-11-26T22:23:57.370Z
closed_at: 2026-12-03T08:02:21.971Z
close_reason: The post-load fixes for interrupted history spools (607104d88), provider slot defaults (a3a4f7dfe), and transient readiness timeouts (ee8a08f33) landed on main with focused tests.
resolution: null
duplicate_of: null
---
Independent review found that Ctrl-C or hangup exits the server without lifespan cleanup, leaving a named history spool after automatic startup. Use an anonymous temporary file, consume the serve-only intent, and keep temp-storage refusal isolated from app shutdown.
