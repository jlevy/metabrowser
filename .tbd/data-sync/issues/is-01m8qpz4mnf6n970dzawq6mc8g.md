---
type: is
id: is-01m8qpz4mnf6n970dzawq6mc8g
title: Use shared notices for pull request and guided review failures
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/design-system.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-01T02:29:30.900Z
updated_at: 2026-12-01T02:44:11.882Z
started_at: 2026-12-01T02:29:56.078Z
---
The stack comparison uses shared notice boxes under mb-9t8z. Individual PR refresh failures, partial Conversation history, unpainted Docs or Changes, and Guided Review load failures still include plain status text. Check the visible PR and shared guide paths together. Reuse the appropriate shared notice boxes and adjacent actions. Show a delayed progress indicator only when a fetch is confirmed and preserve cached content, focus, keyboard order, and compact freshness and connection metadata. Cover waiting, active loading, recovered content, and failure in browserless sessions and verify the affected layout in Chrome.
