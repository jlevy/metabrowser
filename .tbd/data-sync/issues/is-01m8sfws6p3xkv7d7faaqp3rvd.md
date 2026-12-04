---
type: is
id: is-01m8sfws6p3xkv7d7faaqp3rvd
title: Shorten Metabrowser development and CI feedback cycles
kind: task
status: in_progress
priority: 2
version: 7
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46618209107
    at: 2026-12-01T19:16:16.192Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46713919122
    at: 2026-12-01T19:16:16.201Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
child_order_hints:
  - is-01m8t37gwkj48c23ybmwcdbery
  - is-01m91fmm225zz7ab2p4dh4qx1f
hold: null
hold_until: null
created_at: 2026-12-01T19:04:22.480Z
updated_at: 2026-12-04T21:33:50.528Z
started_at: 2026-12-01T19:04:25.328Z
---
Measure latest comparable local and hosted CI phases. Remove proven duplicate work and speed focused feedback while preserving exact-head release and merge evidence. Audit timing, local reuse, runner caches, and applicable security boundaries in parallel. Ship measured isolated fixes as separate PRs.

## Notes

Main runs 46618209107 and 46713919122 had comparable total runner work but the latter waited a median 385 seconds for Chrome jobs versus 2 seconds earlier. Separate focused changes in progress: combine goldens/serial with one locked install (134 workflow-checker tests passed and make dry run proves two npm ci calls become one), and normal exact-head full-verification pre-push mode. Keep all existing checks. Refresh the stale Chrome shard weights and evaluate release-job parallelism separately.

Reviewed local hook commit 0a857d614b0dcb94f04d85385fabcc8dc17536c3 runs full make verify inside an exact clean-head ordinary push and preserves normal lint/test pushes. All 61 focused tests passed, including real Git-to-Lefthook transport and visible verified-head output. Combined CI head 601d00c9eb312e7d95a3b517a05c7c7f25146f70 shares locked installation between golden and serial checks and refreshes the stale generated shard weights. 134 check-CI and 90 shard-plan tests passed. Held-out PR replay preserves all 101 Chrome tests and six shards, with a projected 39-second improvement in the longest shard. Full publication gates remain. The larger serialized release gain is tracked on mb-9xab.
