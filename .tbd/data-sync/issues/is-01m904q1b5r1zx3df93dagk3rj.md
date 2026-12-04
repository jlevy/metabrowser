---
type: is
id: is-01m904q1b5r1zx3df93dagk3rj
title: Use the selected-choice accent on standalone toggle chips
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1071
    at: 2026-12-04T10:23:23.254Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z03tbdszr34c4m6jwmwzhv
hold: null
hold_until: null
review: null
created_at: 2026-12-04T09:03:40.900Z
updated_at: 2026-12-04T10:41:34.058Z
started_at: 2026-12-04T09:05:02.130Z
closed_at: 2026-12-04T10:41:34.055Z
close_reason: Shared controls and the Sessions chooser were qualified in Chrome and the CLI. The table golden verifies the stable Live label, pressed state, held-count tooltip and no paused reads.
resolution: null
duplicate_of: null
---
Give standalone toggle chips a neutral off state and the existing blue single-choice palette when on. Keep their border color, border width, type weight and footprint fixed across state changes. Verify the shared style in both themes.
