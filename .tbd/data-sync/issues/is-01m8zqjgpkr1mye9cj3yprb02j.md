---
type: is
id: is-01m8zqjgpkr1mye9cj3yprb02j
title: Wire the Codex parent-and-child session hierarchy into conversation
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10
labels:
  - streaming
dependencies: []
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
hold: null
hold_until: null
review: null
created_at: 2026-12-04T05:14:01.298Z
updated_at: 2026-12-04T05:31:03.897Z
started_at: 2026-12-04T05:27:00.012Z
closed_at: 2026-12-04T05:31:03.896Z
close_reason: Nested Codex hierarchy, rollup and conversation navigation verified
resolution: null
duplicate_of: null
---
Verify authoritative parent-child relationships, including nested, archived and unavailable rollouts. Show the hierarchy and observed rollup in Conversation with stable links and clear coverage. Verify descendants, navigation, missing metadata, and cycle safety.

## Notes

The viewer reads native Codex spawn edges with a legacy thread-metadata fallback. It renders ancestry, nested children, status, coverage, and a deduplicated observed usage rollup. Delegated tool events link each recorded child target to its conversation.

Verified nested fixtures, cycles and missing metadata, indexed-only descendants, direct and Back navigation, and the authenticated hierarchy in the live local viewer.
