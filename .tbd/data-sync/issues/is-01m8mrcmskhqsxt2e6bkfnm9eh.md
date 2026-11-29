---
type: is
id: is-01m8mrcmskhqsxt2e6bkfnm9eh
title: Keep Values copy controls in the upper corner of their fields
kind: bug
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/969#pullrequestreview-6105316140
    at: 2026-11-29T23:20:42.450Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
parent_id: is-01m8mqcvkx3az47cke8ghzghfn
hold: null
hold_until: null
created_at: 2026-11-29T22:56:38.706Z
updated_at: 2026-11-29T23:20:42.451Z
started_at: 2026-11-29T23:00:13.650Z
---
Anchor copy to the first line at logical inline end and reserve its control width. Verify long rows and narrow panes place copy within its own field without growing the row or clipping the control.
