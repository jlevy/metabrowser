---
type: is
id: is-01ma8vccn18jndemcggfdsp6px
title: "Review A A10 (pull request #1134): Bound _ephemeral_ready LRU and make cancel_pulse_location thread-safe across loops"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:26.561Z
updated_at: 2026-12-20T04:46:59.839Z
started_at: 2026-12-20T04:36:48.916Z
closed_at: 2026-12-20T04:46:59.839Z
close_reason: "Fixed in 86bb5e488: bounded _ephemeral_ready as an OrderedDict at _MAX_READY_ENTRIES and shared thread-safe _cancel_task (call_soon_threadsafe) across cancel_location and clear_sync; verified by test_ephemeral_ready_bounded_and_cancel_pulse_location_cross_thread."
resolution: null
duplicate_of: null
---
Low. src/metabrowser/git/pulse.py:1857, 1900-1906, 2251, 2749-2755. Unbounded _ephemeral_ready; cancel_location lacks call_soon_threadsafe. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
