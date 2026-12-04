---
type: is
id: is-01m906whjxhj6t0zr3z5kwcmxd
title: Chart active agent turns over time
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1074
    at: 2026-12-04T10:29:59.497Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yr5x0x42rba6z349yhjg4n
hold: null
hold_until: null
review: null
created_at: 2026-12-04T09:41:38.524Z
updated_at: 2026-12-04T10:34:20.474Z
started_at: 2026-12-04T09:47:16.671Z
closed_at: 2026-12-04T10:34:20.470Z
close_reason: CLI and Chrome qualified recorded Codex concurrency. The six-hour preview returned 73 intervals and marked partial source coverage.
resolution: null
duplicate_of: null
---
Measure concurrent distinct sessions including subagents from recorded turn boundaries. Verify historical coverage for Codex and Claude and expose unavailable intervals.
