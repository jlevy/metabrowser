---
type: is
id: is-01m1mv9zzrzt294qxymy3bnhfh
title: "PR #101 R3.4: change batches are invalidation-only, so the host re-buys facts"
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-08-23-pluggable-inventory-engine.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m0r8xt95921dabcddjjm7csf
parent_id: is-01m0r7eg6f4a4xee33ryv8sjfs
hold: null
hold_until: null
created_at: 2026-09-03T23:57:44.824Z
updated_at: 2026-12-01T23:10:54.341Z
started_at: 2026-12-01T23:10:54.341Z
---
DEFER. One EntryQuery read-back per dirty path plus a second full crossing per merged change because every mutation also dirties DIAGNOSTICS. A 10k-file npm install costs ~50k read-back entries, and a batch that degrades to all_dirty is cheaper than a precise one. An optional bounded facts field on ChangeBatch is additive now and a wire break after release.
