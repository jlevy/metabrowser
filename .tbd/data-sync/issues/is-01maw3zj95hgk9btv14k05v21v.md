---
type: is
id: is-01maw3zj95hgk9btv14k05v21v
title: "Cloud Status popover: guarantee zero layout shift across all tabs as live counts, rates, and durations update"
kind: task
status: open
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-19-structured-event-log.md
labels: []
dependencies: []
parent_id: is-01m7wysap12x9d1xp4zz3m4sds
child_order_hints:
  - is-01maw5tfbf29jjmm7kqs3qm1m2
  - is-01maw5tj4rybwh7dxa7mh7gre1
  - is-01mawd2t7g2j2sj2k74bqe8443
created_at: 2026-12-27T16:05:17.731Z
updated_at: 2026-12-27T18:44:21.359Z
---
Audit every tab (Timeline, Errors, By kind, Latency, GitHub) plus the tab bar, meter strip, and summary strip inside #network-status-panel so live streaming updates (counts, bytes, 10s speeds, active tasks, error badges, row durations, reset countdowns) never shift widths, wrap/unwrap, or change popover dimensions. Enforce with tabular-nums, fixed grid/table column templates, min-widths on dynamic counters, and a Chrome layout-stability test.
