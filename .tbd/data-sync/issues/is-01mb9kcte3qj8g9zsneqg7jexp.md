---
type: is
id: is-01mb9kcte3qj8g9zsneqg7jexp
title: Expose recent connectivity transitions ring buffer in /api/health and surface cause/recovery in Cloud Status popover
kind: bug
status: closed
priority: 2
version: 2
labels: []
dependencies: []
parent_id: is-01mb9kc18h4y42dmy02w3wzfzr
review: null
created_at: 2027-01-01T21:44:48.289Z
updated_at: 2027-01-02T00:30:01.695Z
closed_at: 2027-01-02T00:30:01.695Z
close_reason: "Merged in PRs #1428 and #1431 (Stack #1434)"
resolution: null
duplicate_of: null
---
Keep a bounded ring buffer of recent connectivity transitions (timestamp, host, from/to state, duration, cause, probe verdict/latency, triggering error) on ConnectivityCoordinator and expose it in GET /api/health. Update health-status.js to distinguish local server loss (No server) from remote host issues (GitHub offline / GitHub slow), render per-host cause/probe/next-probe/Check now in the Cloud Status popover, and keep a subtle recent-recovery summary visible after turning green.
