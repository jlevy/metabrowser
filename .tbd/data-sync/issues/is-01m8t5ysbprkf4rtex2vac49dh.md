---
type: is
id: is-01m8t5ysbprkf4rtex2vac49dh
title: Expire inactive Quick Search comparison prefetch picks
kind: bug
status: open
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1007#pullrequestreview-6143260337
    at: 2026-12-02T01:30:03.595Z
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
created_at: 2026-12-02T01:29:56.850Z
updated_at: 2026-12-27T15:40:26.573Z
---
PR #1007 at 00efee884 can warm a stale search result after its query changes. The remembered PR remains in future five-slot neighbor queues after Escape or a non-PR selection. Clear the inactive pick and revalidate the current row as the delay expires. Exercise the timer and bounded queue.
