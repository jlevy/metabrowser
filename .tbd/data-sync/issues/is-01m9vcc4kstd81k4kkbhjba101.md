---
type: is
id: is-01m9vcc4kstd81k4kkbhjba101
title: "PR #1117 B1: loadPage finally calls renderPanel before refreshHistory without supersede: true"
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
created_at: 2026-12-14T22:57:02.072Z
updated_at: 2026-12-15T00:23:38.830Z
started_at: 2026-12-14T22:57:04.399Z
closed_at: 2026-12-15T00:23:38.830Z
close_reason: "Fixed B1 in 5667690: skipped intermediate renderPanel in loadPage finally during stale/recovery handoff and passed supersede: true; verified in git-panel-behavior.js"
resolution: null
duplicate_of: null
---
PR #1117 finding B1 (High)
Locations: src/metabrowser/static/git-panel.js:883-895, 3792
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6341093538
Summary: loadPage finally calls renderPanel before refreshHistory without supersede: true
