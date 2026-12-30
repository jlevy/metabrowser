---
type: is
id: is-01mb4d00yecdbcd0wz4yqnkgx5
title: "PR #1332 B7: SQLite f.<bool>=contains:true disagrees with q=true and memory.py"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-94432f89@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4czjr6jwk3d9c6t0jxb2kp
hold: null
hold_until: null
review: null
created_at: 2026-12-30T21:16:45.389Z
updated_at: 2026-12-30T22:10:26.415Z
started_at: 2026-12-30T21:16:46.334Z
closed_at: 2026-12-30T22:10:26.415Z
close_reason: "Fixed in d2d65bc on PR #1332; CI green (run 52848254865)"
resolution: null
duplicate_of: null
---
Severity: Low. PR #1332. Location: src/metabrowser/builtin_plugins/sqlite/reader.py:756-762,782-793. Review: https://github.com/jlevy/metabrowser/pull/1332#pullrequestreview-6566285139
