---
type: is
id: is-01m8zp96tef05ht3azsjs60nre
title: "PR #1068 A1: preserve the registered analyzer as immutable text evidence"
kind: bug
status: in_progress
priority: 2
version: 3
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1068
    at: 2026-12-04T04:51:29.476Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T04:51:27.692Z
updated_at: 2026-12-04T04:51:29.477Z
started_at: 2026-12-04T04:51:28.809Z
---
BasedPyright treats the archived diagnostic analyzer as maintained Python. Preserve its exact preregistered bytes under an evidence text filename and update the record reference.
