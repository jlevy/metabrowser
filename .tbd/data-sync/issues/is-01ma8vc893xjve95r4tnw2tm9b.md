---
type: is
id: is-01ma8vc893xjve95r4tnw2tm9b
title: "Review A A1 (pull request #1134): Shield single-flight task and handle supersession / state=None concurrency"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:22.082Z
updated_at: 2026-12-20T04:46:56.545Z
started_at: 2026-12-20T04:36:45.542Z
closed_at: 2026-12-20T04:46:56.545Z
close_reason: "Fixed in 86bb5e488: shielded shared task with asyncio.shield, linked superseded jobs via replaced_by so active sync=1 callers join cleanly without CancelledError, and deduplicated/cancelled state=None jobs by head_oid; verified by test_single_flight_shield_supersession_and_state_none_concurrency."
resolution: null
duplicate_of: null
---
High. src/metabrowser/git/pulse.py:2009-2024, 2062-2065. Unshielded await task, supersession cancelling sync=1 callers, state=None cross-request cancellation. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
