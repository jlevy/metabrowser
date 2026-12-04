---
type: is
id: is-01m8ytevpx9qxv7ndgp4y1fvk7
title: Embed child-agent timelines in the session conversation
kind: task
status: open
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1071
    at: 2026-12-04T08:31:53.776Z
labels:
  - streaming
dependencies: []
parent_id: is-01m8yr5xgm13rab9w9hvdxeywb
child_order_hints:
  - is-01m9019gcjgk75chgdnk0x9pfd
  - is-01m9019gtqvn5ceqc4ff4bdjr3
  - is-01m9019h8xrxvprgkt8159t8gv
  - is-01m9019hpzj3xq1n0pwvda3gf2
  - is-01m902qvps6t6f56ems6j26c0s
created_at: 2026-12-03T20:45:12.796Z
updated_at: 2026-12-04T08:31:53.777Z
---
Load child transcripts on demand using recorded child thread IDs and skip inherited context when the rollout provides a child-history boundary. Show recorded plans and child status independently with source JSON for each event.
