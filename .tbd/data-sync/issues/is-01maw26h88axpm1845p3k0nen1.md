---
type: is
id: is-01maw26h88axpm1845p3k0nen1
title: "Event-log summary strip: drop redundant From in compact popover, keep Unfinished column always present, and lock tabular column widths against wrapping"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-19-structured-event-log.md
labels: []
dependencies: []
parent_id: is-01m7wysap12x9d1xp4zz3m4sds
review: null
created_at: 2026-12-27T15:34:08.902Z
updated_at: 2026-12-27T21:43:50.002Z
closed_at: 2026-12-27T21:43:50.002Z
close_reason: "Merged PR #1262 into main"
resolution: null
duplicate_of: null
---
The event-log summary box (RECORDS / SPANS / COVERS / FROM / UNFINISHED) changes column widths, wraps/unwraps dynamically, and pops the UNFINISHED column in and out. Fix: drop FROM from the compact popover summary (keep full timestamp as tooltip on COVERS), keep a fixed stable set of columns across all tabs (including always showing UNFINISHED as muted 0 when none, or fixed-width grid columns with tabular-nums and no-wrap) so nothing ever jumps, wraps, or pops in/out.
