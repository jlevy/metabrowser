---
type: is
id: is-01m91as5msezteb0r2c4gdaz3z
title: Show model names without repetitive Codex prefixes in model usage charts
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T20:15:00.947Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yr5x0x42rba6z349yhjg4n
child_order_hints:
  - is-01m91f2sx8jjz24taqqf0bjx56
hold: null
hold_until: null
review: null
created_at: 2026-12-04T20:08:56.725Z
updated_at: 2026-12-04T21:24:06.688Z
started_at: 2026-12-04T20:12:33.723Z
closed_at: 2026-12-04T20:33:16.330Z
close_reason: "Implemented in stacked PR #1091 at d61ff1d2e. Verified on real Codex and in Chrome, in both themes and at wide and narrow widths. CLI and browserless transcripts cover rate normalization, independent history, held-clock changes and stale replies."
resolution: null
duplicate_of: null
---
List model identifiers such as codex-auto-review and gpt-6.2-astra without the repeated Codex prefix in the model legend and corresponding model labels. Preserve distinct underlying series identity. Follow up in Spike real-time log viewing, outside the current release.
