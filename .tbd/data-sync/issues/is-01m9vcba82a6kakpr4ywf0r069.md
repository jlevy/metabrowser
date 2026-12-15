---
type: is
id: is-01m9vcba82a6kakpr4ywf0r069
title: "PR #1117 A4: bodyAnswered leaks pinned: true on revert and keeps dead Show earlier comparison after eviction"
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
created_at: 2026-12-14T22:56:35.073Z
updated_at: 2026-12-15T00:23:23.242Z
started_at: 2026-12-14T22:56:38.895Z
closed_at: 2026-12-15T00:23:23.242Z
close_reason: "Fixed A4 in 5667690: cleared pinned on revert and stripped earlier on evicted sameLook adoption; verified in github-stack-page-session.js"
resolution: null
duplicate_of: null
---
PR #1117 finding A4 (Medium)
Locations: src/metabrowser/builtin_plugins/github/stack-page.js:743-773
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6340871141
Summary: bodyAnswered leaks pinned: true on revert and keeps dead Show earlier comparison after eviction
