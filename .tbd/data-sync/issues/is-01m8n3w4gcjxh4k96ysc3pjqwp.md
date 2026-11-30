---
type: is
id: is-01m8n3w4gcjxh4k96ysc3pjqwp
title: Keep warmed filename search responsive in large repositories
kind: bug
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-07-17-scalable-file-search.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/974
    at: 2026-11-30T02:35:25.584Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01kxnx9waq2h69ey9kb0mcg5hq
hold: null
hold_until: null
created_at: 2026-11-30T02:17:20.651Z
updated_at: 2026-11-30T02:35:25.586Z
started_at: 2026-11-30T02:17:21.691Z
---
A common literal filename query can take multiple seconds to display file matches in a sizable repository while pull request matches arrive quickly. This is filename and path search, not content search. Reproduce separately with a warm and a cold file catalog, then identify the query, catalog readiness, scheduling and result-rendering costs. Preserve fuzzy match ordering, keyboard behavior and late-file/cap semantics while fixing the measured delay. Demonstrate the normal UI and exact production query path with a public large fixture.
