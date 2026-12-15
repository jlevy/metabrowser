---
type: is
id: is-01m9vcbe7rk1wnwcz919b4rjcn
title: "PR #1117 A5: anchoredScrollTop propagates NaN and Infinity on non-finite inputs"
kind: bug
status: closed
priority: 2
version: 3
delegate: antigravity-94af4ce1@macbookpro
labels: []
dependencies: []
parent_id: is-01m9vcajzhn2dkt60ztm5efkc0
hold: null
hold_until: null
review: null
created_at: 2026-12-14T22:56:39.156Z
updated_at: 2026-12-15T00:23:26.285Z
started_at: 2026-12-14T22:56:41.374Z
closed_at: 2026-12-15T00:23:26.285Z
close_reason: "Fixed A5 in 5667690: guarded anchoredScrollTop against non-finite inputs; verified in browser-primitives-behavior.js"
resolution: null
duplicate_of: null
---
PR #1117 finding A5 (Medium)
Locations: src/metabrowser/static/plugin-sdk-views.js:3887-3892
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6340871141
Summary: anchoredScrollTop propagates NaN and Infinity on non-finite inputs
