---
type: is
id: is-01m8q6k22fnerym0kkx2dfkzty
title: Avoid offering a record grid that will reject an oversized YAML file
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ctxev3fsj2c86tpsrvadsq
hold: null
hold_until: null
created_at: 2026-11-30T21:43:17.833Z
updated_at: 2026-11-30T22:11:38.044Z
started_at: 2026-11-30T21:43:52.040Z
---
A real 11 MiB YAML record list returns status too_large with record_table=true from the bounded Values projection. The browser mounts the record grid, which then refuses with HTTP 422 source_unreadable because the full parser has an 8 MiB default bound. Keep valid medium record grids and route an over-limit list to the shared size notice and working View Source action or a genuinely available bounded preview. Preserve read bounds and prove the behavior for plain, Git-pinned and compressed sources. Full-file streaming and arbitrary-position paging remain in mb-cyo4.

## Notes

Astra accepted 0e0b73c4. The combined installed development wheel 71c5ef90 returned status=too_large with record_table=false against the original 11 MiB case. The production browserless golden verified the shared notice and clicked View Source action, while eligible grids remain available. Targeted integration passed; the standalone full gate remains queued.
