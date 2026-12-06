---
type: is
id: is-01m96g3qfyetc5y7zcpn3bey4n
title: Add out-of-band host/NetLog sidecar, Chrome warmup slot, and prospective first_row_ms tail gate
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
delegate: unknown@spud10.local
labels: []
dependencies: []
parent_id: is-01m93n3d1r399f5mwhzrm5tmqx
hold: null
hold_until: null
review: null
created_at: 2026-12-06T20:18:17.724Z
updated_at: 2026-12-06T22:54:26.114Z
started_at: 2026-12-06T20:19:26.582Z
closed_at: 2026-12-06T22:54:26.114Z
close_reason: "Merged PR #1110 (head eeb04b12d, Review A findings A1-A8 resolved, Review B approved, CI 47712151657 green)."
resolution: null
duplicate_of: null
---
Implement service-scoped Linux cgroup v2/PSI/steal telemetry, opt-in redacted Chrome NetLog summary, pre-schedule Chrome/Xvfb warmup slot, and prospective series_tail median/p95 + paired-ratio gate for first_row_ms on branch codex/perf-loop-instrumentation-and-tail-gate.

## Notes

Opened PR #1110 at head 914d10fd79a4c6979a46da05adae0b5432c8c067; Review A and hosted CI running.
