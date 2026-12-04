---
type: is
id: is-01m916b4hybj6wyej6m78jkhxb
title: Preserve diff highlighting through rendered table striping
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1087
    at: 2026-12-04T19:09:26.695Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m9186qegxafnveks9cm1z78a
parent_id: is-01m8xcc180grb24bb1vx2ft9q3
hold: null
hold_until: null
created_at: 2026-12-04T18:51:22.554Z
updated_at: 2026-12-04T19:23:55.215Z
started_at: 2026-12-04T18:51:24.049Z
---
Rendered Markdown tables can place opaque header or stripe colors over the green added-content band. Reuse semantic table and diff tokens with translucent paint in diff context. Keep normal Document appearance and table contrast. Check added and changed tables, regular and alternating rows including headers, in light and dark layouts.
