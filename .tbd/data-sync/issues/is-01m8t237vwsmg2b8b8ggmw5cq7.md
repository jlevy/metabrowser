---
type: is
id: is-01m8t237vwsmg2b8b8ggmw5cq7
title: "PR #1003 B8: step 0.5's counting rule and bounds are incomplete"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t22mq9gdcqky1tgmmcz068
hold: null
hold_until: null
created_at: 2026-12-02T00:22:28.475Z
updated_at: 2026-12-02T00:58:24.058Z
started_at: 2026-12-02T00:22:33.058Z
closed_at: 2026-12-02T00:58:24.058Z
close_reason: "B8: fixed in 1f573a6a8: step 0.5 counts by fdu projection (navigation two reports), names each bound's fdu source or none, pending-tallies reports a bounded child count with a more flag; Phase 1 tests the count. Dispositions: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331161938"
resolution: null
duplicate_of: null
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B8, severity Low. plan :407-421; wire_models.py:273-274; server.py:3326-3341; events_route.py:494-498, :1218-1221, :1249; contract.py:98-102; fdu opened/read.rs:576, engine_contract.rs:1696. Fix: count by fdu projection (U4's level is one per Selection, so navigation is two reports); a structural test of the count; name the fdu source of each bound or mark it as having none; pending-tallies reports a bounded child count with a more flag.
