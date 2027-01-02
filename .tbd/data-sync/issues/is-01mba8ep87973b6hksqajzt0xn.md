---
type: is
id: is-01mba8ep87973b6hksqajzt0xn
title: "Phase 5D-1: Eliminate agents-monitor full-catalog rescan storms and O(N) cold ticks"
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1473
    at: 2027-01-02T08:54:23.561Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
hold: null
hold_until: null
created_at: 2027-01-02T03:52:49.619Z
updated_at: 2027-01-02T08:54:23.562Z
started_at: 2027-01-02T06:13:49.270Z
---
Replace forced full-home cat.refresh(0.0, force=True) on every 1 s transcript append with O(1) single-session update_session_from_file, add incremental antigravity.discover_since over conversation_summaries.db, and replace _cold_backfill_home O(all files) per-second lstat/SQLite scans with a revision-keyed bulk-checkpoint queue that does zero cold work once caught up.
