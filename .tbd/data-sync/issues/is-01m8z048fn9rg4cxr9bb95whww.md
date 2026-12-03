---
type: is
id: is-01m8z048fn9rg4cxr9bb95whww
title: Build resumable Metabrowser recent and follow reads
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: claude-code@spud10.local
labels:
  - streaming
dependencies: []
parent_id: is-01m8yr5y03y83gazsrm0gcrmjr
hold: null
hold_until: null
created_at: 2026-12-03T22:24:16.884Z
updated_at: 2026-12-03T23:16:17.310Z
started_at: 2026-12-03T22:26:40.450Z
---
Use one append framing and cursor contract across browser and CLI. Reconcile file generations, authenticate source reopen, handle complete UTF-8 records and rotation, and expose recoverable gaps with bounded work.

## Notes

Current main worktree has descriptor-safe recent and continuation pages through metabrowser.plugin_api.read_live_file. Focused tests cover split records, resets, bounded backlogs and oversize gaps. Still open for historical before cursors and multi-source recovery.
