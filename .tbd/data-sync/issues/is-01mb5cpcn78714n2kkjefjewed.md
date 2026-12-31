---
type: is
id: is-01mb5cpcn78714n2kkjefjewed
title: "PR #1339 A1: Counts must mean measured source lines"
kind: bug
status: closed
priority: 0
version: 3
delegate: codex-tracking-1339
labels: []
dependencies: []
parent_id: is-01mb5cmtc6nn707ngscb1jfx6b
hold: null
hold_until: null
review: null
created_at: 2026-12-31T06:30:44.134Z
updated_at: 2026-12-31T07:02:03.629Z
started_at: 2026-12-31T06:31:14.491Z
closed_at: 2026-12-31T07:02:03.629Z
close_reason: "Fixed in https://github.com/jlevy/metabrowser/commit/b426df81f427e6a2d8fe96e8eaeb842c4746067d: removed canvas/graph UI; used measured report totals and folder remainders; corrected cache and lifecycle behavior; isolated static Code grids from shared grids; updated guides and release tests. Coordinator confirmed real FDU/Chrome, browserless checks, 12 golden commands and backend regressions."
resolution: null
duplicate_of: null
---
PR #1339 review A1. Severity: Blocker. Review URL: https://github.com/jlevy/metabrowser/pull/1339#issuecomment-8246337894. References: src/metabrowser/builtin_plugins/code_analysis/terrain-layout.js:206-220; karyotype-layout.js:290-303; code-analysis-model.js:683-696. Required outcome: Use report totals directly, show coverage, preserve measured zero, mark unsupported rows unmeasured, drop averages and skip layouts. Confirm mixed code/comment-only/unsupported input. Coordinator owns implementation, evidence, disposition replies and merge. Keep open until coordinator authorizes closure.
