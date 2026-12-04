---
type: is
id: is-01m914awqme74ftn1qbvvvpzm9
title: Review and verify both view-layout PR layers
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1090
    at: 2026-12-04T19:43:00.501Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T19:43:00.502Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m912w1ajv9te17p6znvc993m
hold: null
hold_until: null
created_at: 2026-12-04T18:16:17.394Z
updated_at: 2026-12-04T20:28:38.373Z
started_at: 2026-12-04T19:05:55.907Z
---
Run browser design and functional review, record evidence in the plan spec, add changelog and guides, and verify the formal remote stack and both exact-head CI results.

## Notes

Stack 1064 verified. #1081, #1085 and #1090 passed hosted checks. The #1091 follow-up passed the live Codex preview, wide and narrow Chrome in both themes, the six-hour backfill and all four interval selections. The roster/disclosure, oversized Conversation source Tree, browserless/CLI transcripts and 89 focused Python tests passed. Astra found and rechecked the held-read race and duration-label fix. Full local and final leaf CI qualification remain in progress.
