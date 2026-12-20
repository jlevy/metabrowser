---
type: is
id: is-01ma87axyd9phw36d5fcnqhb5c
title: "PR #1130 A1: Update cli-github-pulls.tryscript.md with object: none on --show /pulls"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-b5b5500d@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87afha714qvzse5xzwx9yf
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:39:07.212Z
updated_at: 2026-12-19T22:47:14.803Z
started_at: 2026-12-19T22:39:54.358Z
closed_at: 2026-12-19T22:47:14.803Z
close_reason: "Fixed in 23f52e94a: updated cli-github-pulls.tryscript.md with object: none; confirmed by tryscript run."
resolution: null
duplicate_of: null
---
Severity: Blocker. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: tests/golden/cli-github-pulls.tryscript.md:896-929. Missing object: none lines after route: on three --show /pulls blocks, causing CI goldens failure.
