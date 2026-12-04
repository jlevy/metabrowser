---
type: is
id: is-01m91a8qfjx1as09p6fbwnmbzh
title: Give input and output tokens independent live scales
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T20:06:56.503Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m912w1ajv9te17p6znvc993m
hold: null
hold_until: null
review: null
created_at: 2026-12-04T19:59:57.932Z
updated_at: 2026-12-04T20:33:16.300Z
started_at: 2026-12-04T20:05:12.063Z
closed_at: 2026-12-04T20:33:16.300Z
close_reason: "Implemented in stacked PR #1091 at d61ff1d2e. Verified on real Codex and in Chrome, in both themes and at wide and narrow widths. CLI and browserless transcripts cover rate normalization, independent history, held-clock changes and stale replies."
resolution: null
duplicate_of: null
---
Keep aligned time bins and opposite growth directions in one card, use independent ratcheting token scales, and give the two baselines a small visible break with separate labeled bounds.
