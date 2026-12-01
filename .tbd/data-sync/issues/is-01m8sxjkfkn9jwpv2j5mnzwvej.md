---
type: is
id: is-01m8sxjkfkn9jwpv2j5mnzwvej
title: "PR #1003 A15: The old adoption-gate beads have no disposition"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:29.011Z
updated_at: 2026-12-01T23:15:21.737Z
started_at: 2026-12-01T23:03:35.639Z
closed_at: 2026-12-01T23:15:21.737Z
close_reason: "A15: fixed in `b506e5f46`: each bead is decided. `mb-iyu7` is step 0.7, re-parented under Phase 0: text-mode `metab --walk` reads through the coordinator, and `--stream` stays the walker's record sequence by design. `mb-6o0l` is Open Question 3, re-parented under Phase 1. `mb-l2eh` is answered by G1 and G2 and closes when 1.6's benchmark records the reread cost, also under Phase 1. One part of the finding is rebutted: `mb-iyu7` is not stale. Only the JSON and YAML paths read through `runtime.coordinator` (`walk.py` around `inventory_provider_from_environment`). Text mode still goes `walk_report` → `walk_collect` → `walk_tree`, and `--stream` goes `stream_entries` → `walk_tree` (`walk.py`, `cli/walk_cli.py`)."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A15, severity Low. mb-6o0l, mb-iyu7, mb-l2eh under mb-8127; plan:475-476. Fix: decide each in the plan.
