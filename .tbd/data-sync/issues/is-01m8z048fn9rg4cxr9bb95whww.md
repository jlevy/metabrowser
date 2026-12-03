---
type: is
id: is-01m8z048fn9rg4cxr9bb95whww
title: Build resumable Metabrowser recent and follow reads
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: claude-code@spud10.local
labels:
  - streaming
dependencies: []
parent_id: is-01m8yr5y03y83gazsrm0gcrmjr
hold: null
hold_until: null
created_at: 2026-12-03T22:24:16.884Z
updated_at: 2026-12-03T22:31:30.556Z
started_at: 2026-12-03T22:26:40.450Z
---
Use one append framing and cursor contract across browser and CLI. Reconcile file generations, authenticate source reopen, handle complete UTF-8 records and rotation, and expose recoverable gaps with bounded work.

## Notes

Extracted bounded, complete-line byte framing from the existing SSE endpoint. Two focused framing tests and read-only production SSE smokes for the Claude and Codex fixtures passed. The resumable multi-source cursor, generations and recent-window transport remain open.
