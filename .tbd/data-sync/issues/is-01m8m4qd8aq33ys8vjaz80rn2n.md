---
type: is
id: is-01m8m4qd8aq33ys8vjaz80rn2n
title: Make Values row indentation consistent at every depth
kind: bug
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961
    at: 2026-11-29T17:29:45.864Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290635636
    at: 2026-11-29T17:39:53.937Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290641432
    at: 2026-11-29T17:39:53.938Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/cc5047c9cc0b2dcdbf947a3d17d4c6eb8e56ed11
    at: 2026-11-29T18:31:47.024Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46295690455
    at: 2026-11-29T18:31:47.025Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:12:59.913Z
updated_at: 2026-11-29T18:44:06.109Z
started_at: 2026-11-29T17:13:18.978Z
closed_at: 2026-11-29T18:44:06.108Z
close_reason: "PR #961 merged as cc5047c9c. Full make verify 46290641432 and post-merge main CI 46295690455 attempt 2 passed. Verified the native preview serves the merged renderer and stylesheet."
resolution: null
duplicate_of: null
---
Nested Values cells replace the base inset, making the first level much shallower than later ones. Add the shared tree indentation per level to the ordinary cell padding and keep page controls aligned with their rows.

## Notes

Chrome red baseline nested steps were 4.4, 14, 14, 14 px. After adding the ordinary cell inset to the shared tree-indent step, four levels measured 16, 16, 16, 16 and the continuation still aligned.
