---
type: is
id: is-01mahsstrjgwdewr62xxhr56j4
title: Fix tight 0.5 s timeout flake in test_event_log.py:249 on macOS spawn_tool
kind: bug
status: closed
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1149
    at: 2026-12-23T16:25:59.577Z
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-23T15:54:59.729Z
updated_at: 2026-12-23T17:05:52.369Z
started_at: 2026-12-23T15:56:32.017Z
closed_at: 2026-12-23T17:05:52.369Z
close_reason: "Merged macOS test_event_log timeout fix in PR #1149"
resolution: null
duplicate_of: null
---
tests/test_event_log.py::test_a_gh_that_never_answers_ends_timeout_with_where_it_stalled hardcodes timeout_s=0.5, leaving only ~66 ms of margin above measured idle macOS spawn_tool guardian + /bin/sh startup latency (371-434 ms measured 2026-12-23), causing deterministic failures under parallel pytest load. Raise timeout_s to 2.0 s and record the measurement beside it.
