---
type: is
id: is-01m8t5ytzfpxf2585pgw03dqtn
title: Verify foreground response while hidden Pulls lines prefetch
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1007#pullrequestreview-6143260337
    at: 2026-12-02T01:30:04.775Z
labels: []
dependencies: []
parent_id: is-01m8t2hw5pah3x7vff1k1v6cjr
created_at: 2026-12-02T01:29:58.506Z
updated_at: 2026-12-02T01:30:04.778Z
---
PR #1007 at 00efee884 lowers the idle deadline to 16 ms for hidden and visible line reads and removes quiet gating. Keep hidden reads behind foreground work or measure paired time to first usable comparison and Pulls paint across both schedulers.
