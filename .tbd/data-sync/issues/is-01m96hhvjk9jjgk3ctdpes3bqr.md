---
type: is
id: is-01m96hhvjk9jjgk3ctdpes3bqr
title: Measure and reduce incremental Agents Conversation startup
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-06T20:59:36.970Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47700716961
    at: 2026-12-06T20:59:38.638Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/pull/1091#pullrequestreview-6213172914
    at: 2026-12-06T20:59:38.654Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93vzqzt68kxhh13tfkr5vva
hold: null
hold_until: null
created_at: 2026-12-06T20:43:29.192Z
updated_at: 2026-12-06T20:59:38.654Z
started_at: 2026-12-06T20:45:29.941Z
---
Measure page startup and Markdown requests on real local sessions without recording private payloads. Reduce work that blocks already-visible replies and avoid repeated intermediate render states.
