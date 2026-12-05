---
type: is
id: is-01m93w5ytyt3dk0h7rkr7z98ex
title: Pair tool calls with results and render structured activity
kind: feature
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93vzqzt68kxhh13tfkr5vva
hold: null
hold_until: null
created_at: 2026-12-05T19:51:30.397Z
updated_at: 2026-12-05T20:19:35.418Z
started_at: 2026-12-05T20:02:47.094Z
---
Pair tool calls with output by provider identity. Keep ordered chunks, command, cwd, status, duration, exit code and errors when recorded. Add structured search, file and MCP result previews using shared components, with exact source per record and a readable generic fallback.

## Notes

Draft PR #1091 projects recorded command, cwd, status, exit code, duration and output. Exact provider IDs link loaded records across pages. A shared disclosure with ordered output chunks and structured tool previews remains open.

Bounded local corroboration on Dec 5: sampled the recent ends of twelve Codex and twelve Claude rollout files with type-only aggregation. Codex showed function/custom-tool calls and outputs, plus turn start/complete events. Claude showed tool_use, tool_result and thinking blocks. Cross-representation collisions and quiet or missing states are exercised using synthetic fixtures. Native UI walkthrough is separately tracked by mb-yqoy.
