---
type: is
id: is-01m906zvq9gy8cdtya9745jvwj
title: Investigate focused stack navigation dropping the selected PR row
kind: bug
status: in_progress
priority: 1
version: 3
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47307422194/job/144954014356
    at: 2026-12-04T09:43:49.185Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T09:43:27.208Z
updated_at: 2026-12-04T09:43:49.186Z
started_at: 2026-12-04T09:43:48.731Z
---
Main CI 47307422194 Chrome on Python 3.12 moved the route to /pull/8 and the filter to All, but the selected sidebar row stayed absent and lost focus. Compare with existing nav reveal issues, identify the exact cause, and preserve the focused-row assertions before release.
