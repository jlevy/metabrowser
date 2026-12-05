---
type: is
id: is-01m93w5zv0ham4nrx576h0fpxk
title: Render recorded turn, plan and background-task lifecycles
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
created_at: 2026-12-05T19:51:31.423Z
updated_at: 2026-12-05T20:15:02.985Z
started_at: 2026-12-05T20:13:15.649Z
---
Model recorded turn phases, reasoning summaries, plans, task state, compaction, cancellation, failure and background work. Test stable item identity, follow/paused replay, retained focus and scroll. Reuse mb-rqu7 for Claude family lineage and mb-cchl for nested and provider qualification. Historical records without state stay explicitly unknown.

## Notes

Draft PR #1091 renders recorded plan text, task snapshots, turn outcomes and compaction/error markers. Stable lifecycle reconciliation and desktop walkthrough remain open.
