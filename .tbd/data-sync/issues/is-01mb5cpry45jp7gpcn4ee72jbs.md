---
type: is
id: is-01mb5cpry45jp7gpcn4ee72jbs
title: "PR #1339 A11: Canvas tooltips can identify the wrong file"
kind: bug
status: closed
priority: 2
version: 3
delegate: codex-tracking-1339
labels: []
dependencies: []
parent_id: is-01mb5cmtc6nn707ngscb1jfx6b
hold: null
hold_until: null
review: null
created_at: 2026-12-31T06:30:56.707Z
updated_at: 2026-12-31T07:02:03.913Z
started_at: 2026-12-31T06:31:14.987Z
closed_at: 2026-12-31T07:02:03.913Z
close_reason: "Fixed in https://github.com/jlevy/metabrowser/commit/b426df81f427e6a2d8fe96e8eaeb842c4746067d: removed canvas/graph UI; used measured report totals and folder remainders; corrected cache and lifecycle behavior; isolated static Code grids from shared grids; updated guides and release tests. Coordinator confirmed real FDU/Chrome, browserless checks, 12 golden commands and backend regressions."
resolution: null
duplicate_of: null
---
PR #1339 review A11. Severity: Medium. Review URL: https://github.com/jlevy/metabrowser/pull/1339#issuecomment-8246337894. References: src/metabrowser/builtin_plugins/code_analysis/plate-host.js:283-307; src/metabrowser/static/app.js:3048-3057. Required outcome: Omit canvas surfaces in report-only release. Future hit changes must change anchor identity. Coordinator owns implementation, evidence, disposition replies and merge. Keep open until coordinator authorizes closure.
