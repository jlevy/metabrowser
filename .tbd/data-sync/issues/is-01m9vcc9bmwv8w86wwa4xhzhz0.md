---
type: is
id: is-01m9vcc9bmwv8w86wwa4xhzhz0
title: "PR #1117 B3: Stale body.followed persists across absent/pending stack states"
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
created_at: 2026-12-14T22:57:06.931Z
updated_at: 2026-12-15T00:23:44.231Z
started_at: 2026-12-14T22:57:09.597Z
closed_at: 2026-12-15T00:23:44.231Z
close_reason: "Fixed B3 in 5667690: suppressed/cleared stale body.followed across pending and absent stack states; verified in github-stack-page-session.js"
resolution: null
duplicate_of: null
---
PR #1117 finding B3 (Medium)
Locations: src/metabrowser/builtin_plugins/github/stack-page.js:676-683, 765-773
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6341093538
Summary: Stale body.followed persists across absent/pending stack states
