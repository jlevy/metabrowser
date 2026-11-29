---
type: is
id: is-01m8ms6mnjkjy20bfyctqg654d
title: "PR #968 A4: Distinguish front matter change gutters in forced colors"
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
created_at: 2026-11-29T23:10:50.544Z
updated_at: 2026-11-29T23:13:00.379Z
started_at: 2026-11-29T23:10:59.720Z
closed_at: 2026-11-29T23:13:00.379Z
close_reason: Fixed at b37473930e88e4386198c764db370c3424649fba. Test evidence and dispositions at https://github.com/jlevy/metabrowser/pull/968#issuecomment-7264287323
resolution: null
duplicate_of: null
---
Medium. src/metabrowser/builtin_plugins/diff/styles.css:982 draws identical gutters for additions and removals under forced colors. Preserve direction without color. https://github.com/jlevy/metabrowser/pull/968#pullrequestreview-6105283632
