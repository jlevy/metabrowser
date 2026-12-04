---
type: is
id: is-01m901qceq9fr3stwf9tnzwqy5
title: Remove repeated plugin stylesheet probes from the browser shell
kind: task
status: in_progress
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1070
    at: 2026-12-04T08:24:51.464Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47297800170
    at: 2026-12-04T08:30:48.544Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T08:11:26.550Z
updated_at: 2026-12-04T08:30:48.910Z
started_at: 2026-12-04T08:11:38.246Z
---
Measure the released browser shell on current main, avoid repeated plugin stylesheet filesystem probes by using the asset stamp, and verify that live and unstamped plugins still see stylesheet changes. This is diagnostic work separate from release qualification.

## Notes

PR #1070 head 742fa5701 includes both senior-review fixes and a regression test whose unstamped cases fail under the old gate. Exp-148 retained 7 paired runs: 18 to 0 stylesheet probes and identical config, warm config 0.213 to 0.064 ms. Focused suite passed 452 tests, Ruff and Python types passed. Hosted make verify run 47297800170 and normal PR CI are pending. This does not clear the exp-147 release hold.
