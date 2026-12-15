---
type: is
id: is-01m9vcccdxasf3e61g63sbzehy
title: "PR #1117 B4: visibleScrollAnchor lacks surviving-row fallback when top file is renamed or deleted"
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
created_at: 2026-12-14T22:57:10.075Z
updated_at: 2026-12-15T00:23:47.974Z
started_at: 2026-12-14T22:57:14.709Z
closed_at: 2026-12-15T00:23:47.974Z
close_reason: "Fixed B4 in 5667690: added surviving-row fallback and zero-height check in visibleScrollAnchor; verified in github-pull-files-focus-behavior.js"
resolution: null
duplicate_of: null
---
PR #1117 finding B4 (Medium)
Locations: src/metabrowser/builtin_plugins/github/pull-files-view.js:417-439, 503-509
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6341093538
Summary: visibleScrollAnchor lacks surviving-row fallback when top file is renamed or deleted
