---
type: is
id: is-01mb4r0w3gg0az35svgrat0y24
title: "PR #1342 A4: Move json_safe_tree and JSON encoding off the event loop in structured/__init__.py"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
created_at: 2026-12-31T00:29:27.528Z
updated_at: 2026-12-31T00:29:29.761Z
started_at: 2026-12-31T00:29:29.759Z
---
Review A (A4 High, https://github.com/jlevy/metabrowser/pull/1342#pullrequestreview-6567692027). structured/__init__.py:74-96: run _envelope off the asyncio event loop via asyncio.to_thread.
