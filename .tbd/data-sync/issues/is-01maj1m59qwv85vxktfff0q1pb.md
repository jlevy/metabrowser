---
type: is
id: is-01maj1m59qwv85vxktfff0q1pb
title: "CI overhaul Phase 0: resilient ci_report, fresh shard weights, macos-app concurrency, and parity deduplication"
kind: task
status: in_progress
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-23-fast-ci-and-release-engineering.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1151
    at: 2026-12-23T19:23:35.750Z
delegate: antigravity-4554c475@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01maj1m5y07231q3vysx1x3k7w
parent_id: is-01m7wysgm9rg3fdch55nst1wrn
hold: null
hold_until: null
created_at: 2026-12-23T18:11:42.518Z
updated_at: 2026-12-23T19:23:35.753Z
started_at: 2026-12-23T18:12:16.776Z
---

## Notes

PR #1151 opened (https://github.com/jlevy/metabrowser/pull/1151) with resilient ci_report, refreshed shard_weights.json, lightened feature-branch pre_push.py (lint-check + directly changed unit/golden tests), macos-app.yml concurrency/timeout fix, parity dedup, and approved plan spec. Waiting for CI to merge to main.
