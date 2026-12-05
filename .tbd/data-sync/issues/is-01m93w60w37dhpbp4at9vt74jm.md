---
type: is
id: is-01m93w60w37dhpbp4at9vt74jm
title: Add transcript search and stable links to turns and records
kind: feature
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93vzqzt68kxhh13tfkr5vva
hold: null
hold_until: null
created_at: 2026-12-05T19:51:32.482Z
updated_at: 2026-12-05T20:15:00.979Z
started_at: 2026-12-05T20:02:47.082Z
---
Make it possible to find and reopen an individual turn or record in a long transcript with retained focus and position. Preserve identity across paging and append. Keep source-specific bounds and reuse complete archive and structured-record pagination from mb-txl1.

## Notes

Draft PR #1091 implements literal case-insensitive Find within loaded rows, retained match identity through append and prepend, and keyboard navigation. Archive/index-backed search and generation-verified links remain open.
