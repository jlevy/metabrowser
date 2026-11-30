---
type: is
id: is-01m8q4j4fhjd38k2khm37wzxf2
title: "gui-demo: unit tests in make test, no Chrome or macOS needed"
kind: task
status: open
priority: 2
version: 2
labels: []
dependencies:
  - type: blocks
    target: is-01m8q4j9qgexfz4p89pz55607v
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
created_at: 2026-11-30T21:07:50.383Z
updated_at: 2026-11-30T21:08:10.547Z
---
node:test suites for scenario schema validation, overlays (stateAt, stateKey, eventTimes, stageSize, frame mode), composeStage on a small fixture track, cadence, and the seeded pointer and typing profiles' determinism; wired into make test / make verify so CI runs them.
