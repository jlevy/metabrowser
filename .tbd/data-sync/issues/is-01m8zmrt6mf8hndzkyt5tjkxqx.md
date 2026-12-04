---
type: is
id: is-01m8zmrt6mf8hndzkyt5tjkxqx
title: Defer ordinary JSONL projection when opening Tail
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
labels:
  - streaming
dependencies: []
parent_id: is-01m8yr5y03y83gazsrm0gcrmjr
created_at: 2026-12-04T04:25:01.907Z
updated_at: 2026-12-04T04:25:01.907Z
---
The oversized JSONL fallback opens Tail without a full projection. Opening Tail on files below that threshold still uses the existing eager agent or unknown JSONL projection. Measure that work, then defer it to the views that need it without changing their behavior. Cover direct Tail entry and switching to existing views through the CLI and browser.
