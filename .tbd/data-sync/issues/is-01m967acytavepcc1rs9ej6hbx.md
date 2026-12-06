---
type: is
id: is-01m967acytavepcc1rs9ej6hbx
title: Show whole token counts and per-minute readings
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8yr5x0x42rba6z349yhjg4n
hold: null
hold_until: null
created_at: 2026-12-06T17:44:39.127Z
updated_at: 2026-12-06T17:53:29.426Z
started_at: 2026-12-06T17:46:06.366Z
---
Use exact grouped integers for token counts and label scales and recent packets without decimals. Round token rates only at display time. Preserve raw usage, bucket math and request rates.

## Notes

At cc3e0fa88, meter axes and recent packet counts use grouped integers. The two token rates round at render time, including their tooltips. Chrome checks behavior with a seven-digit real count; chart aggregation and request-rate precision stay as before.
