---
type: is
id: is-01m8nyyghzjr9d5v9admz198n8
title: Investigate intermittent macOS relative-path Git stop under parallel load
kind: bug
status: in_progress
priority: 2
version: 3
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T10:11:45.609Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-11-30T10:10:30.020Z
updated_at: 2026-11-30T10:11:45.610Z
started_at: 2026-11-30T10:11:45.282Z
---
On the docs-only CLI 0.15.0 prep commit 6fee314a5, the parallel macOS pre-push suite reported one failure in test_git_process_group.py::test_a_stop_knows_git_launched_by_a_relative_path while 11,337 other tests passed. The exact isolated test passed in 0.77 s, and exact current product 996b8c10b passed full hosted verification. The retained helper PID proves launch reached the helper, while the timeout records no information about owned-group recognition, signal delivery, or remaining process state. Capture those phases before altering process ownership or timing.
