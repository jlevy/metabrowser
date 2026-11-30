---
type: is
id: is-01m8q6k22fnerym0kkx2dfkzty
title: Avoid offering a record grid that will reject an oversized YAML file
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
labels: []
dependencies: []
parent_id: is-01m8ctxev3fsj2c86tpsrvadsq
created_at: 2026-11-30T21:43:17.833Z
updated_at: 2026-11-30T21:43:17.833Z
---
A real 11 MiB YAML record list returns status too_large with record_table=true from the bounded Values projection. The browser mounts the record grid, which then refuses with HTTP 422 source_unreadable because the full parser has an 8 MiB default bound. Keep valid medium record grids and route an over-limit list to the shared size notice and working View Source action or a genuinely available bounded preview. Preserve read bounds and prove the behavior for plain, Git-pinned and compressed sources. Full-file streaming and arbitrary-position paging remain in mb-cyo4.
