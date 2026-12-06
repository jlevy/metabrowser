---
type: is
id: is-01m96hhvjk9jjgk3ctdpes3bqr
title: Measure and reduce incremental Agents Conversation startup
kind: bug
status: closed
priority: 2
version: 5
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
review: null
created_at: 2026-12-06T20:43:29.192Z
updated_at: 2026-12-06T21:05:14.491Z
started_at: 2026-12-06T20:45:29.941Z
closed_at: 2026-12-06T21:05:14.491Z
close_reason: "Implemented and reviewed in PR #1091 at f379a4c44. Chrome verified shared Tree directions in standalone JSON/YAML and Conversation, and first-page overlap without a duplicate request. All 19 hosted verification jobs passed in run 47700716961. Remaining work is tracked in mb-m9uk, mb-erfy, mb-0rm2, and the stack merge blocker in mb-ce2s."
resolution: null
duplicate_of: null
---
Measure page startup and Markdown requests on real local sessions without recording private payloads. Reduce work that blocks already-visible replies and avoid repeated intermediate render states.
