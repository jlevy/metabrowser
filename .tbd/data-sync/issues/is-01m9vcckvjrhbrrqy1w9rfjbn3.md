---
type: is
id: is-01m9vcckvjrhbrrqy1w9rfjbn3
title: "PR #1117 B6: Live refresh to/from 0 rows leaves stale liveNotice failure banner stuck"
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
created_at: 2026-12-14T22:57:17.682Z
updated_at: 2026-12-15T00:23:52.159Z
started_at: 2026-12-14T22:57:20.390Z
closed_at: 2026-12-15T00:23:52.159Z
close_reason: "Fixed B6 in 5667690: cleared liveNotice and failureAnnounced across 0-row live transitions in table-view.js; verified in table-view-session.js"
resolution: null
duplicate_of: null
---
PR #1117 finding B6 (Low)
Locations: src/metabrowser/builtin_plugins/table/table-view.js:671-686, 927-928
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6341093538
Summary: Live refresh to/from 0 rows leaves stale liveNotice failure banner stuck
