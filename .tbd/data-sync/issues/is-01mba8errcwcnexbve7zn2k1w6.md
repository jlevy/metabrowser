---
type: is
id: is-01mba8errcwcnexbve7zn2k1w6
title: "Phase 5D-2: Single-IPC cached KPress fragment batching and parallel session-open waterfall"
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1476
    at: 2027-01-02T08:54:24.324Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
hold: null
hold_until: null
created_at: 2027-01-02T03:52:52.202Z
updated_at: 2027-01-02T08:54:24.325Z
started_at: 2027-01-02T08:54:23.945Z
---
Add bounded server-side fragment LRU cache and single-IPC render_inert_batch op in markdown_projection_worker.py, non-blocking worker pre-warm on Agents entry, parallel conversation.js mount with session header in session.js, throttled/conditional header updates on agents:update, and tail-first viewport prerender budget in conversation.js.
