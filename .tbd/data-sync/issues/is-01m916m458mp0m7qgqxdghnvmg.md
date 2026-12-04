---
type: is
id: is-01m916m458mp0m7qgqxdghnvmg
title: Keep the parent Conversation selected when a child source is unavailable
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1081
    at: 2026-12-04T19:05:56.703Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m912w1ajv9te17p6znvc993m
hold: null
hold_until: null
review: null
created_at: 2026-12-04T18:56:17.061Z
updated_at: 2026-12-04T19:05:56.704Z
started_at: 2026-12-04T18:56:57.427Z
closed_at: 2026-12-04T19:05:56.286Z
close_reason: null
resolution: null
duplicate_of: null
---
Review of PR #1081 found that a separately navigated child at depth zero can invoke the automatic root Events fallback. Keep unavailable child notices within the child view and test the automatic entry path.
