---
type: is
id: is-01m8m53dnycp21y5hs0p3s7se4
title: Share Tree syntax colors with YAML and JSON Values
kind: task
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961
    at: 2026-11-29T17:29:46.320Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290635636
    at: 2026-11-29T17:39:54.401Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46290641432
    at: 2026-11-29T17:39:54.403Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/cc5047c9cc0b2dcdbf947a3d17d4c6eb8e56ed11
    at: 2026-11-29T18:31:47.425Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46295690455
    at: 2026-11-29T18:31:47.426Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:19:33.562Z
updated_at: 2026-11-29T18:44:06.127Z
started_at: 2026-11-29T17:21:42.940Z
closed_at: 2026-11-29T18:44:06.127Z
close_reason: "PR #961 merged as cc5047c9c. Full make verify 46290641432 and post-merge main CI 46295690455 attempt 2 passed. Verified the native preview serves the merged renderer and stylesheet."
resolution: null
duplicate_of: null
---
Color preview tokens and expanded scalar rows using the same syntax colors as Tree. Preserve YAML and JSON spelling and semantic token boundaries when preview text is truncated.

## Notes

Chrome compared Values preview and expanded Colors against Tree for all five semantic colors in both JSON and YAML. API golden captures typed Unicode code-point ranges and bounded page size. The global CSS relocation added 88 bytes in a matching gzip sample.
