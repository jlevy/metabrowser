---
type: is
id: is-01m8yr5xgm13rab9w9hvdxeywb
title: Page complete agent session history into conversation and structured records
kind: feature
status: open
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
labels:
  - streaming
dependencies:
  - type: blocks
    target: is-01m8zqq8vvz19br3y5ctfej125
parent_id: is-01m8ypthmn6m5dscxfsk8t4wm5
child_order_hints:
  - is-01m8ytevpx9qxv7ndgp4y1fvk7
created_at: 2026-12-03T20:05:22.579Z
updated_at: 2026-12-04T05:16:37.114Z
---
Make every retained record addressable with exact time, source and position. Page complete stored sessions in order, then attach a gap-aware live cursor and reuse projection across history and following.
