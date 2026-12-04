---
type: is
id: is-01m901qceq9fr3stwf9tnzwqy5
title: Remove repeated plugin stylesheet probes from the browser shell
kind: task
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1070
    at: 2026-12-04T08:24:51.464Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T08:11:26.550Z
updated_at: 2026-12-04T08:24:51.966Z
started_at: 2026-12-04T08:11:38.246Z
---
Measure the released browser shell on current main, avoid repeated plugin stylesheet filesystem probes by using the asset stamp, and verify that live and unstamped plugins still see stylesheet changes. This is diagnostic work separate from release qualification.

## Notes

PR #1070 is pinned to eb59ab34cc90c3bcdcaa5ac77916c5e3da0c6a94. Exp-148 compared seven interleaved ASGI pairs: 18 to 0 direct stylesheet probes, identical asset configuration, warm plugin configuration 0.213 to 0.064 ms. 451 focused cases, Ruff, and basedpyright passed. Hosted full verification and reviews are pending. Exp-147 release verdict is independent.
