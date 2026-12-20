---
type: is
id: is-01ma8h8fr8y6bpywem6xfs1wmc
title: "Pulse Phase 1 Layer 1: Measurement gate, PulseIndexService, and GET /api/git/pulse"
kind: feature
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1134
    at: 2026-12-20T04:14:02.224Z
delegate: antigravity-f9c9953b@192.168.2.128
labels: []
dependencies:
  - type: blocks
    target: is-01ma8h8g81z85c4czxsyz309g5
parent_id: is-01ma7gv679da694p7ks1j1987b
child_order_hints:
  - is-01ma8vc7ehe8fvc8a6w9z25c80
  - is-01ma91bz2zhn6qn423rdrt95xd
hold: null
hold_until: null
review: null
created_at: 2026-12-20T01:32:32.903Z
updated_at: 2026-12-20T20:22:50.269Z
started_at: 2026-12-20T01:32:49.386Z
closed_at: 2026-12-20T20:22:50.269Z
close_reason: "Merged in PR #1134 via Formal Stack #1137 into main (e7f6c55)."
resolution: null
duplicate_of: null
---
Benchmark single-pass git log header walks and net git diff --shortstat across small/medium/large repos; implement src/metabrowser/git/pulse.py (PulseIndexService single-flight background indexer with fast-forward old_tip..new_tip incremental updates, ref_state memoization, build_scoped_etag, shallow detection, default vs all-branch tallies, cadence buckets, weekday array, active branches, top contributors, bounded net churn) and mount GET /api/git/pulse with sync=1, goldens, parity rows, and arch-git.md updates.
