---
type: is
id: is-01m8ms6m2152qbd2x827sxy3cj
title: "PR #968 A3: Preserve front matter value line breaks"
kind: bug
status: closed
priority: 2
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8ms6hq2w3n7n5z57gbyevyh
hold: null
hold_until: null
created_at: 2026-11-29T23:10:49.920Z
updated_at: 2026-11-29T23:13:00.355Z
started_at: 2026-11-29T23:10:57.076Z
closed_at: 2026-11-29T23:13:00.355Z
close_reason: Fixed at b37473930e88e4386198c764db370c3424649fba. Test evidence and dispositions at https://github.com/jlevy/metabrowser/pull/968#issuecomment-7264287323
resolution: null
duplicate_of: null
---
Medium. src/metabrowser/builtin_plugins/diff/diff-markdown.js:309 projects literal text but the diff flattens its newlines. Preserve line breaks and measure wrapping at 320 px. https://github.com/jlevy/metabrowser/pull/968#pullrequestreview-6105283632
