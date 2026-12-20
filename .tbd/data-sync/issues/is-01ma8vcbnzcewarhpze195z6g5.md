---
type: is
id: is-01ma8vcbnzcewarhpze195z6g5
title: "Review A A8 (pull request #1134): Redact and bound exc.stderr_summary in event_log span attributes"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:25.566Z
updated_at: 2026-12-20T04:46:59.113Z
started_at: 2026-12-20T04:36:48.169Z
closed_at: 2026-12-20T04:46:59.113Z
close_reason: "Fixed in 86bb5e488: replaced raw stderr attribute with stderr_tail=event_log.redact(exc.stderr_summary) on failed git_pulse.read span; verified by test_failed_walk_event_log_span_redacts_and_bounds_stderr."
resolution: null
duplicate_of: null
---
Medium. src/metabrowser/git/pulse.py:2223-2232. Raw stderr written to span.end without event_log.redact. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
