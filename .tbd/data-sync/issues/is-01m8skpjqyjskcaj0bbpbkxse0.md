---
type: is
id: is-01m8skpjqyjskcaj0bbpbkxse0
title: "Phase 3: decide the default inventory provider"
kind: task
status: in_progress
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8skp2883hjbds8e41zaknj1
hold: null
hold_until: null
created_at: 2026-12-01T20:10:53.566Z
updated_at: 2026-12-01T23:12:10.953Z
started_at: 2026-12-01T23:10:54.347Z
---
Phase 3 of docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md: a decision, not a stack. Starts when no unsupported or known difference remains (only accepted ones, such as the treemap's per-folder colouring under fdu, maintainer decision 3 of 2026-12-01), fdu publishes wheels for every target Metabrowser installs on (musl Linux, Windows ARM64, free-threaded CPython; fdu-8fu0 covers the last), and the serving benchmark shows no regression against Python. The decision weighs each accepted difference.
