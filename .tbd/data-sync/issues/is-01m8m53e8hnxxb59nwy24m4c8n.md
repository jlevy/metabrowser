---
type: is
id: is-01m8m53e8hnxxb59nwy24m4c8n
title: Grow expanded Values rows cumulatively
kind: task
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961
    at: 2026-11-29T17:29:46.821Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290635636
    at: 2026-11-29T17:39:55.090Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290641432
    at: 2026-11-29T17:39:55.103Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/cc5047c9cc0b2dcdbf947a3d17d4c6eb8e56ed11
    at: 2026-11-29T18:31:47.834Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46295690455
    at: 2026-11-29T18:31:47.835Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:19:34.160Z
updated_at: 2026-11-29T18:44:06.161Z
started_at: 2026-11-29T17:21:42.973Z
closed_at: 2026-11-29T18:44:06.161Z
close_reason: "PR #961 merged as cc5047c9c. Full make verify 46290641432 and post-merge main CI 46295690455 attempt 2 passed. Verified the native preview serves the merged renderer and stylesheet."
resolution: null
duplicate_of: null
---
Keep every already-visible row. More adds 16, then 32, then 64, and keeps doubling until the collection ends, at the root and in each branch. Keep continuation aligned with the rows.

## Notes

Chrome preserved row identity while appending through a 72-row root and 142-item branch. Browserless sessions covered root and branch through 270, split continuation, mid-batch error and retry, focus, and cancellation.
