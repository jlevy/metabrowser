---
type: is
id: is-01mb5cpm6zy95e927j6n9hnv9h
title: "PR #1339 A6: Graph totals mix scopes"
kind: bug
status: closed
priority: 1
version: 3
delegate: codex-tracking-1339
labels: []
dependencies: []
parent_id: is-01mb5cmtc6nn707ngscb1jfx6b
hold: null
hold_until: null
review: null
created_at: 2026-12-31T06:30:51.871Z
updated_at: 2026-12-31T07:02:03.794Z
started_at: 2026-12-31T06:31:14.947Z
closed_at: 2026-12-31T07:02:03.794Z
close_reason: "Fixed in https://github.com/jlevy/metabrowser/commit/b426df81f427e6a2d8fe96e8eaeb842c4746067d: removed canvas/graph UI; used measured report totals and folder remainders; corrected cache and lifecycle behavior; isolated static Code grids from shared grids; updated guides and release tests. Coordinator confirmed real FDU/Chrome, browserless checks, 12 golden commands and backend regressions."
resolution: null
duplicate_of: null
---
PR #1339 review A6. Severity: High. Review URL: https://github.com/jlevy/metabrowser/pull/1339#issuecomment-8246337894. References: src/metabrowser/builtin_plugins/code_analysis/graph_model.py:453-465; code-analysis-model.js:717-759. Required outcome: Omit affected advanced graph UI in report-only release. Future graph aggregates must precede truncation or label subset and hotspot scope. Coordinator owns implementation, evidence, disposition replies and merge. Keep open until coordinator authorizes closure.
