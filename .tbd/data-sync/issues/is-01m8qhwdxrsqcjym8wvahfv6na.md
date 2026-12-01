---
type: is
id: is-01m8qhwdxrsqcjym8wvahfv6na
title: Isolate variability in the release tally performance comparison
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8qggczycmm87fjykkd43ef9
hold: null
hold_until: null
created_at: 2026-12-01T01:00:39.222Z
updated_at: 2026-12-01T01:00:39.943Z
started_at: 2026-12-01T01:00:39.942Z
---
The first five release rehearsal pairs matched rows and tallies with tally median 522.6 to 525.1 ms. The independent repeat preserved equivalent results but measured 730.2 to 1293.3 ms across marginal medians amid concurrent shared-host checks. The slowdown is in the post-index concurrent tally measurement. Separate native and CLI feature branches from current main with identical locked dependencies and repeat in both orders before accepting the release performance result.
