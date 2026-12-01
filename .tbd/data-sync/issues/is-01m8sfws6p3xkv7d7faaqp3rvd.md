---
type: is
id: is-01m8sfws6p3xkv7d7faaqp3rvd
title: Shorten Metabrowser development and CI feedback cycles
kind: task
status: in_progress
priority: 2
version: 4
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
hold: null
hold_until: null
created_at: 2026-12-01T19:04:22.480Z
updated_at: 2026-12-01T19:16:16.201Z
started_at: 2026-12-01T19:04:25.328Z
---
Measure latest comparable local and hosted CI phases. Remove proven duplicate work and speed focused feedback while preserving exact-head release and merge evidence. Audit timing, local reuse, runner caches, and applicable security boundaries in parallel. Ship measured isolated fixes as separate PRs.

## Notes

Main runs 46618209107 and 46713919122 had comparable total runner work but the latter waited a median 385 seconds for Chrome jobs versus 2 seconds earlier. Separate focused changes in progress: combine goldens/serial with one locked install (134 workflow-checker tests passed and make dry run proves two npm ci calls become one), and normal exact-head full-verification pre-push mode. Keep all existing checks. Refresh the stale Chrome shard weights and evaluate release-job parallelism separately.
