---
type: is
id: is-01m8yr5x0x42rba6z349yhjg4n
title: Build a scoped agent usage ledger for live rates and historical totals
kind: feature
status: in_progress
priority: 2
version: 18
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
delegate: codex@spud10
labels:
  - streaming
dependencies: []
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
child_order_hints:
  - is-01m8ys9sgzqx5p3vtmr56ffr7q
  - is-01m8yvm72b6nqt04xjcq5q98sb
  - is-01m8yy9q9x8xt0a4c6d7qkmavk
  - is-01m8yyr4nz6xedcfx0g91vr9g5
  - is-01m905kb03zgwrd2yav19gvf07
  - is-01m905kf0sg2jq1f4ax3p7ss9w
  - is-01m906wff2364n9eyfj2q2tyt8
  - is-01m906whjxhj6t0zr3z5kwcmxd
  - is-01m91ajs70sjj6zgbade90n23f
  - is-01m91as51e5pemn5f697zcb3fs
  - is-01m91as5msezteb0r2c4gdaz3z
  - is-01m91qsmecxqhjwnjcsvjrzm9j
  - is-01m91zz8739yzh486v6ddt0p3j
  - is-01m967acytavepcc1rs9ej6hbx
  - is-01m96er8g1hgrqb6zk3x03ad59
  - is-01m96er9he6wgpcdv71nhzs493
hold: null
hold_until: null
created_at: 2026-12-03T20:05:22.076Z
updated_at: 2026-12-06T19:54:34.412Z
started_at: 2026-12-04T09:10:35.842Z
---
Use one deduplicated event ledger for all-session and per-session requests and token buckets. Slice by model, provider, project, worktree and origin, with reconciled time ranges and coverage.
