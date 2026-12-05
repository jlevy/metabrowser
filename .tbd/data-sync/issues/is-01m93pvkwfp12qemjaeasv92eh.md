---
type: is
id: is-01m93pvkwfp12qemjaeasv92eh
title: Include Codex sessions with seconds-only timestamps in cold history
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
hold: null
hold_until: null
created_at: 2026-12-05T18:18:28.622Z
updated_at: 2026-12-05T18:18:57.711Z
started_at: 2026-12-05T18:18:57.710Z
---
Cold Codex historical discovery omits sessions when updated_at_ms is null and updated_at is populated. Match the fallback already used by normal session summaries and turn activity. Verify that cold and post-index history include the same supported rows.
