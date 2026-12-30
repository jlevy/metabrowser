---
type: is
id: is-01mb4czw0hfnj4nqxr8qzg8pc7
title: "PR #1332 B2: table-view autoScan hangs on Pause during liveRefresh and suspend/resume on slice 16"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-94432f89@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4czjr6jwk3d9c6t0jxb2kp
hold: null
hold_until: null
review: null
created_at: 2026-12-30T21:16:40.336Z
updated_at: 2026-12-30T22:10:24.377Z
started_at: 2026-12-30T21:16:41.258Z
closed_at: 2026-12-30T22:10:24.377Z
close_reason: "Fixed in d2d65bc on PR #1332; CI green (run 52848254865)"
resolution: null
duplicate_of: null
---
Severity: High. PR #1332. Location: src/metabrowser/builtin_plugins/table/table-view.js:684-694,762,898-900,1070-1083,1116,4306. Review: https://github.com/jlevy/metabrowser/pull/1332#pullrequestreview-6566285139
