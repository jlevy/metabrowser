---
type: is
id: is-01m8m5tcfme0wjzv2y6795ef81
title: Profile cumulative Values near the dense JSON limit
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961#pullrequestreview-6103987532
    at: 2026-11-29T17:32:33.743Z
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
created_at: 2026-11-29T17:32:06.003Z
updated_at: 2026-11-29T17:32:33.749Z
---
At 4,096 flat JSON rows, the final doubling completed in about 601 ms in a one-off Chrome run and preserved row identity and order. Near the existing 40,000-node cap, a late doubling can reparse the same input across many bounded requests and append thousands of rows together. Measure both transport and DOM costs near that limit and evaluate reuse or rendering in batches while keeping cumulative More.
