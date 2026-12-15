---
type: is
id: is-01m9vcbn447m22mp13asw4j97b
title: "PR #1117 A7: Fallback to surviving anchorKey keeps deleted row sub-row pixel offset"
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
created_at: 2026-12-14T22:56:46.205Z
updated_at: 2026-12-15T00:23:31.611Z
started_at: 2026-12-14T22:56:50.726Z
closed_at: 2026-12-15T00:23:31.611Z
close_reason: "Fixed A7 in 5667690: reset kept.offset to 0 on surviving anchorKey fallback; verified in table-view-session.js"
resolution: null
duplicate_of: null
---
PR #1117 finding A7 (Low)
Locations: src/metabrowser/builtin_plugins/table/table-view.js:947-949
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6340871141
Summary: Fallback to surviving anchorKey keeps deleted row sub-row pixel offset
