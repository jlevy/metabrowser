---
type: is
id: is-01m9vcarpm4kwz34nyh9yqqf66
title: "PR #1117 A1: MAX_STALE_AUTO_REFRESHES defeated by page-0 reset and churn test"
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-94af4ce1@macbookpro
labels: []
dependencies: []
parent_id: is-01m9vcajzhn2dkt60ztm5efkc0
hold: null
hold_until: null
review: null
created_at: 2026-12-14T22:56:17.092Z
updated_at: 2026-12-15T00:23:15.609Z
started_at: 2026-12-14T22:56:22.581Z
closed_at: 2026-12-15T00:23:15.609Z
close_reason: "Fixed A1 in 5667690: scoped staleAutoRefreshes reset, cleared retryStaleRefresh, bounded replay retries; verified in git-panel-behavior.js"
resolution: null
duplicate_of: null
---
PR #1117 finding A1 (High)
Locations: src/metabrowser/static/git-panel.js:832-895, tests/dom/git-panel-behavior.js:5606-5641
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6340871141
Summary: MAX_STALE_AUTO_REFRESHES defeated by page-0 reset and churn test
