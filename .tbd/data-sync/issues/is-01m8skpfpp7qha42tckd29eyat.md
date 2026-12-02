---
type: is
id: is-01m8skpfpp7qha42tckd29eyat
title: "Vendor fdu at vendor/fdu, pinned to fdu main where stack #228 merges"
kind: task
status: open
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: null
labels: []
dependencies: []
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T20:10:50.454Z
updated_at: 2026-12-02T00:31:24.107Z
started_at: 2026-12-01T23:10:54.337Z
---
Plan step 0.8, the only Phase 0 step that waits on fdu: starts when fdu stack #228 (now #219 to #235 and #242, the public-types step) merges into fdu main. Needs no other Phase 0 step (review B2 on #1003, 2026-12-02). Land vendor/fdu as a source reference nothing builds, imports, or ships, for reading the engine and preparing upstream fixes against the commit Phase 1 builds on (the reason 8963dd16e gives). Port claude/mb-groundwork-vendor-fdu (8963dd16e) with its pin test, tool exclusions, and docs, pinned to that merge commit rather than v0.6.0. No tag names it, so the pin test records the commit alone until plan step 1.1 ties it to a release.
