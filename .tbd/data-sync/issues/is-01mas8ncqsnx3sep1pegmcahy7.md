---
type: is
id: is-01mas8ncqsnx3sep1pegmcahy7
title: "Redesign MenuMeters activity meter: smooth conveyor motion, live rightmost accumulator, stacked OKLCH telemetry palette, legend, and offline visual mode"
kind: feature
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-26T13:29:23.959Z
updated_at: 2026-12-27T12:45:08.681Z
started_at: 2026-12-26T13:29:58.008Z
closed_at: 2026-12-27T12:45:08.681Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Upgrade the Cloud Status MenuMeters sparkline (header + popover) based on live user review: (1) smooth GPU translate3d leftward conveyor for completed history bars with zero height-transition drop/reappear, phase-locked to server X-Activity-Slot / X-Activity-Slot-Offset-Ms headers on GET /api/health (preserving 304 ETags and JSON schema); (2) distinct pinned rightmost live 1s accumulating bar that grows smoothly and jumps cleanly onto the gliding history tape when its bucket completes; (3) dedicated harmonious OKLCH --meter-* token family (light & dark) with stacked bars (Local, Remote API, Error), clear popover legend, downloaded bytes readout, and per-bar hover details; (4) unmistakable offline visual state shifting meter/legend colors to show local-only operation with Remote API paused/muted.
