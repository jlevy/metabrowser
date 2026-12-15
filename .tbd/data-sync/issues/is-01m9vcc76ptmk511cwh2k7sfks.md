---
type: is
id: is-01m9vcc76ptmk511cwh2k7sfks
title: "PR #1117 B2: answerAction/bodyAnswered skip moved.since check and showEarlierComparison skips controller.start"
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
created_at: 2026-12-14T22:57:04.717Z
updated_at: 2026-12-15T00:23:40.995Z
started_at: 2026-12-14T22:57:06.717Z
closed_at: 2026-12-15T00:23:40.995Z
close_reason: "Fixed B2 in 5667690: checked moved.since === drawnKey, tracked poll since, preserved offer text, triggered controller.start() on Show earlier comparison; verified in stack sessions"
resolution: null
duplicate_of: null
---
PR #1117 finding B2 (High)
Locations: src/metabrowser/builtin_plugins/github/stack-page.js:257, 759, 2560-2564, 3080
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6341093538
Summary: answerAction/bodyAnswered skip moved.since check and showEarlierComparison skips controller.start
