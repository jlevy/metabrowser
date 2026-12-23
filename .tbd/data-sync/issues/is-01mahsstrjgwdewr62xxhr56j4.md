---
type: is
id: is-01mahsstrjgwdewr62xxhr56j4
title: Fix tight 0.5 s timeout flake in test_event_log.py:249 on macOS spawn_tool
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-23T15:54:59.729Z
updated_at: 2026-12-23T15:54:59.729Z
---
tests/test_event_log.py::test_a_gh_that_never_answers_ends_timeout_with_where_it_stalled hardcodes timeout_s=0.5, leaving only ~66 ms of margin above measured idle macOS spawn_tool guardian + /bin/sh startup latency (371-434 ms measured 2026-12-23), causing deterministic failures under parallel pytest load. Raise timeout_s to 2.0 s and record the measurement beside it.
