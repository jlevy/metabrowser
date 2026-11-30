---
type: is
id: is-01m8n23mzbc44jwxkbe0897ew0
title: Size inline code with its surrounding rendered text
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10.local
labels:
  - design-system
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-30T01:46:29.738Z
updated_at: 2026-11-30T01:46:53.871Z
started_at: 2026-11-30T01:46:53.870Z
---
Use the containing text’s computed size for inline code in Markdown headings, prose, tables, and rendered comparisons. Keep the shared monospace face and the existing block-code and compact UI typography roles. Document the distinction and enforce it with browser paint checks.
