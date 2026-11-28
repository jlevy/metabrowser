---
type: is
id: is-01m8hsk0bzwxtsfvqgkar9p35w
title: Read a Git source without switching the served source
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-28-shared-navigation-history.md
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hsk0z0medz8myn1ftjdyyx
parent_id: is-01m8hj8hnhgn8342g68ddfp1ra
hold: null
hold_until: null
created_at: 2026-11-28T19:19:52.446Z
updated_at: 2026-11-28T19:28:45.374Z
started_at: 2026-11-28T19:19:54.454Z
---
Resolve typed sources against the repository authority and scope the returned subject to each read. Preserve checkout and mirror resource lifetime and existing content trust.

## Notes

Checkout resolver and qualified file and folder data reads are implemented in d1db06f95 on codex/source-qualified-routing, with request-local binding and a CLI golden. Moving the branch does not change the fixed revision or the server selection. Standalone mirror support and wiring the rest of the source-scoped serving surface remain.
