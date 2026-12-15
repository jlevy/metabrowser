---
type: is
id: is-01m9vccha4vj9jj190123vm7b3
title: "PR #1117 B5: Boundary guards in preserveScrollAnchor (disconnected before) and liveMerge (negative anchor)"
kind: bug
status: closed
priority: 3
version: 3
delegate: antigravity-94af4ce1@macbookpro
labels: []
dependencies: []
parent_id: is-01m9vcajzhn2dkt60ztm5efkc0
hold: null
hold_until: null
review: null
created_at: 2026-12-14T22:57:15.075Z
updated_at: 2026-12-15T00:23:50.067Z
started_at: 2026-12-14T22:57:17.383Z
closed_at: 2026-12-15T00:23:50.067Z
close_reason: "Fixed B5 in 5667690: guarded preserveScrollAnchor against disconnected before element and liveMerge against negative anchor"
resolution: null
duplicate_of: null
---
PR #1117 finding B5 (Low)
Locations: src/metabrowser/static/plugin-sdk-views.js:3911-3920, src/metabrowser/builtin_plugins/table/table-model.js:1150-1158
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6341093538
Summary: Boundary guards in preserveScrollAnchor (disconnected before) and liveMerge (negative anchor)
