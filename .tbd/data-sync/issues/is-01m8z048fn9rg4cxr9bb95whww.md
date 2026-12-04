---
type: is
id: is-01m8z048fn9rg4cxr9bb95whww
title: Build resumable Metabrowser recent and follow reads
kind: task
status: in_progress
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1062
    at: 2026-12-04T00:03:41.849Z
delegate: claude-code@spud10.local
labels:
  - streaming
dependencies: []
parent_id: is-01m8yr5y03y83gazsrm0gcrmjr
hold: null
hold_until: null
created_at: 2026-12-03T22:24:16.884Z
updated_at: 2026-12-04T00:03:43.479Z
started_at: 2026-12-03T22:26:40.450Z
---
Use one append framing and cursor contract across browser and CLI. Reconcile file generations, authenticate source reopen, handle complete UTF-8 records and rotation, and expose recoverable gaps with bounded work.

## Notes

PR #1062 on codex/live-tail-foundation publishes the recent and resume reader. Historical before cursors and multi-source recovery remain open.
