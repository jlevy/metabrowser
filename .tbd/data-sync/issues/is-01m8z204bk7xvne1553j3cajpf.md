---
type: is
id: is-01m8z204bk7xvne1553j3cajpf
title: Keep the Files branch chooser within its available width for long refs
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-03T22:56:58.738Z
updated_at: 2026-12-03T22:57:14.712Z
started_at: 2026-12-03T22:57:14.711Z
---
Opening the Files navigation ref chooser with a long current branch name expands its panel outward. Reproduce the opened layout at narrow nav widths, constrain the layout while keeping source actions visible and the full ref available for accessible/copy behavior, and cover actual CSS geometry plus existing keyboard/hover behavior. Follow-up to mb-00ft/#1052. Scope: source-ref-selector, styles, focused selector tests, and one CLI changelog fragment.
