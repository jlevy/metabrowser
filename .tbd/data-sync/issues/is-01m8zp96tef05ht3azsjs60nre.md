---
type: is
id: is-01m8zp96tef05ht3azsjs60nre
title: "PR #1068 A1: preserve the registered analyzer as immutable text evidence"
kind: bug
status: closed
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1068
    at: 2026-12-04T04:51:29.476Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/b1dd60bddb4372701800d5d777301b8b78828406
    at: 2026-12-04T05:33:50.927Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T04:51:27.692Z
updated_at: 2026-12-04T05:33:52.284Z
started_at: 2026-12-04T04:51:28.809Z
closed_at: 2026-12-04T05:33:52.284Z
close_reason: "Reviewed byte-preserving evidence retention landed in verified PR #1068"
resolution: null
duplicate_of: null
---
BasedPyright treats the archived diagnostic analyzer as maintained Python. Preserve its exact preregistered bytes under an evidence text filename and update the record reference.
