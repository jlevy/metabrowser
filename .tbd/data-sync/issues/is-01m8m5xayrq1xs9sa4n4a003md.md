---
type: is
id: is-01m8m5xayrq1xs9sa4n4a003md
title: Use shared weights for structured keys and values
kind: task
status: closed
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961
    at: 2026-11-29T17:37:43.980Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290635636
    at: 2026-11-29T17:39:55.672Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290641432
    at: 2026-11-29T17:39:55.673Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961#pullrequestreview-6104012549
    at: 2026-11-29T17:39:56.147Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/cc5047c9cc0b2dcdbf947a3d17d4c6eb8e56ed11
    at: 2026-11-29T18:31:48.245Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46295690455
    at: 2026-11-29T18:31:48.246Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:33:42.743Z
updated_at: 2026-11-29T18:44:06.175Z
started_at: 2026-11-29T17:34:23.972Z
closed_at: 2026-11-29T18:44:06.175Z
close_reason: "PR #961 merged as cc5047c9c. Full make verify 46290641432 and post-merge main CI 46295690455 attempt 2 passed. Verified the native preview serves the merged renderer and stylesheet."
resolution: null
duplicate_of: null
---
Keep the shared syntax palette while making typed scalar values bold and mapping keys regular in YAML and JSON Values and Tree. Use the existing design-system weight tokens.

## Notes

The design system defines normal 400, medium 500 and bold 700. Values and Tree use the existing normal token for keys and bold token for scalar values. Chrome confirmed the two weights and matched all five type colors in JSON and YAML. The earlier assertion reproduced 400 for every type before the change.
