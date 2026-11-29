---
type: is
id: is-01m8m4qd8aq33ys8vjaz80rn2n
title: Make Values row indentation consistent at every depth
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961
    at: 2026-11-29T17:29:45.864Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:12:59.913Z
updated_at: 2026-11-29T17:29:47.791Z
started_at: 2026-11-29T17:13:18.978Z
---
Nested Values cells replace the base inset, making the first level much shallower than later ones. Add the shared tree indentation per level to the ordinary cell padding and keep page controls aligned with their rows.

## Notes

Chrome red baseline nested steps were 4.4, 14, 14, 14 px. After adding the ordinary cell inset to the shared tree-indent step, four levels measured 16, 16, 16, 16 and the continuation still aligned.
