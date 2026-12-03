---
type: is
id: is-01m8x5p5vkm78zmeq6zrn5b627
title: Qualify the macOS alpha with CLI 0.16.0
kind: task
status: in_progress
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1036
    at: 2026-12-03T05:34:10.038Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47042643306
    at: 2026-12-03T05:34:10.039Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47043315514
    at: 2026-12-03T05:34:10.039Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47044021563
    at: 2026-12-03T05:40:10.790Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47044021546
    at: 2026-12-03T05:40:10.792Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47044105423
    at: 2026-12-03T05:40:10.792Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
hold: null
hold_until: null
created_at: 2026-12-03T05:22:58.034Z
updated_at: 2026-12-03T05:40:10.792Z
started_at: 2026-12-03T05:34:02.920Z
---
Set the first macOS alpha to the published and verified CLI 0.16.0 in the Swift version policy and app metadata, assemble native release notes, and verify the exact stabilized native source with a hash-verified real PyPI runtime in hosted macOS CI. Preserve the open signing, notarization, repository, and clean-account release gates.
