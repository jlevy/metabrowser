---
type: is
id: is-01m916b4hybj6wyej6m78jkhxb
title: Preserve diff highlighting through rendered table striping
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8xcc180grb24bb1vx2ft9q3
hold: null
hold_until: null
created_at: 2026-12-04T18:51:22.554Z
updated_at: 2026-12-04T18:51:24.051Z
started_at: 2026-12-04T18:51:24.049Z
---
Rendered Markdown tables can place opaque header or stripe colors over the green added-content band. Reuse semantic table and diff tokens with translucent paint in diff context. Keep normal Document appearance and table contrast. Check added and changed tables, regular and alternating rows including headers, in light and dark layouts.
