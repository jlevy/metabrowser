---
type: is
id: is-01mb9kc18h4y42dmy02w3wzfzr
title: Connectivity robustness and self-diagnosable offline status
kind: epic
status: closed
priority: 1
version: 7
labels: []
dependencies: []
child_order_hints:
  - is-01mb9kc979rwrpceey8wjfmdmt
  - is-01mb9kcgfpq0rx987hmkakmg71
  - is-01mb9kcpqrcz7x2as35dtbsppc
  - is-01mb9kcte3qj8g9zsneqg7jexp
  - is-01mb9kcy0pfa0gvevw8jm7rhzk
review: null
created_at: 2027-01-01T21:44:22.534Z
updated_at: 2027-01-02T00:30:24.556Z
closed_at: 2027-01-02T00:30:24.556Z
close_reason: "All child robustness beads merged via Stack #1434 (#1428, #1431)"
resolution: null
duplicate_of: null
---
Fix the 5 root-cause bugs found during forensic investigation of intermittent red Offline flashes on /view/ (2027-01-01): backend ConnectivityCoordinator state-machine bugs (reachable probe ignored, single-failure threshold, double-counting failures, missing auto-canary timer, missing recent-transitions ring buffer) and frontend Cloud Status popover / Errors tab observability gaps.
