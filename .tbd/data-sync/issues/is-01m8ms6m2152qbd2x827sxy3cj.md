---
type: is
id: is-01m8ms6m2152qbd2x827sxy3cj
title: "PR #968 A3: Preserve front matter value line breaks"
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8ms6hq2w3n7n5z57gbyevyh
hold: null
hold_until: null
created_at: 2026-11-29T23:10:49.920Z
updated_at: 2026-11-29T23:10:57.078Z
started_at: 2026-11-29T23:10:57.076Z
---
Medium. src/metabrowser/builtin_plugins/diff/diff-markdown.js:309 projects literal text but the diff flattens its newlines. Preserve line breaks and measure wrapping at 320 px. https://github.com/jlevy/metabrowser/pull/968#pullrequestreview-6105283632
