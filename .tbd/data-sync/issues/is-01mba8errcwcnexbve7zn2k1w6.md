---
type: is
id: is-01mba8errcwcnexbve7zn2k1w6
title: "Phase 5D-2: Single-IPC cached KPress fragment batching and parallel session-open waterfall"
kind: task
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
created_at: 2027-01-02T03:52:52.202Z
updated_at: 2027-01-02T03:52:52.202Z
---
Add bounded server-side fragment LRU cache and single-IPC render_inert_batch op in markdown_projection_worker.py, non-blocking worker pre-warm on Agents entry, parallel conversation.js mount with session header in session.js, throttled/conditional header updates on agents:update, and tail-first viewport prerender budget in conversation.js.
