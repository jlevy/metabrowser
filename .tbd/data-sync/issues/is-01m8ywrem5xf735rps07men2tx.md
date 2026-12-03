---
type: is
id: is-01m8ywrem5xf735rps07men2tx
title: Scroll live usage bars without fades or in-chart packet flights
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
labels:
  - streaming
dependencies: []
parent_id: is-01m8yvm72b6nqt04xjcq5q98sb
review: null
created_at: 2026-12-03T21:25:24.228Z
updated_at: 2026-12-03T21:37:53.784Z
closed_at: 2026-12-03T21:37:53.783Z
close_reason: Verified solid bar rollover, individual response segments in the current slot, slower outside token paths, fixed scales, and a tooltip anchored at two pointer positions within a bar.
resolution: null
duplicate_of: null
---
Grow only the current bar as usage arrives, then scroll completed bars off the left at full opacity.
