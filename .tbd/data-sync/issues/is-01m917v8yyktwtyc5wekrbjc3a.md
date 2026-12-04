---
type: is
id: is-01m917v8yyktwtyc5wekrbjc3a
title: Requalify the revised CLI after KPress stylesheet preparation
kind: task
status: in_progress
priority: 1
version: 4
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47408912017
    at: 2026-12-04T19:31:35.019Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T19:17:39.933Z
updated_at: 2026-12-04T19:31:35.020Z
started_at: 2026-12-04T19:17:40.778Z
---
After the reviewed runtime change lands, register one installed 0.17.0 comparison against the verified 0.16.0 wheel. Preserve exp-150 admission and performance gates, retain post-profile Navigation/Resource and Server-Timing details plus existing server logs, and keep the exp-150 hold in the record. Gate publication on the exact measured build and all release checks.

## Notes

Offline driver draft assembled in .bench/cli-0170-exp-151-driver. Original capture admission and all actions/limits preserved by structural comparison. Instrumentation reads buffered timing after the original profile completes. Seven deterministic source/shape/timeout tests passed. Exact candidate, independent driver review, and hosted workflow not yet selected or launched.
