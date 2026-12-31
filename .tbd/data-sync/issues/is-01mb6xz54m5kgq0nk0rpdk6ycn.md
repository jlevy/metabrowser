---
type: is
id: is-01mb6xz54m5kgq0nk0rpdk6ycn
title: Unify inline monospace, 0.90x dense tables and document code blocks, and borderless inline pills
kind: task
status: in_progress
priority: 2
version: 3
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1389
    at: 2026-12-31T21:35:44.173Z
delegate: antigravity-52589921@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-31T20:51:51.569Z
updated_at: 2026-12-31T21:35:44.174Z
started_at: 2026-12-31T20:52:06.137Z
---
Remove prose inline code pill borders and --inline-code-unboxed-lift so one unified Step 2 --inline-code-scale (0.960x geom) governs all inline monospace; align rendered Markdown tables (--kpress-font-size-smaller) and Document <pre> code blocks (--code-block-scale, 0.900x geom) on a shared 0.90x dense-inset tier across all 7 fontsets while keeping .chrome-prose (PRs/commits/issues) and tooltips at --chrome-code-block-scale (0.86x) for 0.01px commit-to-diff continuity.
