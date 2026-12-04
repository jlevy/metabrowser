---
type: is
id: is-01m91e1zq6qwp4cfm9c3em8w1t
title: Repair archived release-note links after CLI changelog assembly
kind: bug
status: in_progress
priority: 1
version: 3
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47423498236
    at: 2026-12-04T21:09:04.140Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1097
    at: 2026-12-04T21:09:04.141Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T21:06:11.301Z
updated_at: 2026-12-04T21:09:04.141Z
started_at: 2026-12-04T21:06:34.250Z
---
Main CI run https://github.com/jlevy/metabrowser/actions/runs/47423498236 fails docs relative-link and experiment-storage checks because release assembly removed changelog.d/mb-6ai1.md still linked by the exp-151 archive. Redirect exp-151 and incoming exp-152 to the assembled 0.17.0 changelog; merge current main into PR #1097 and retain exp-152 full verifier completion without clearing its independent performance hold.
