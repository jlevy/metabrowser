---
type: is
id: is-01m8t2yd8t73njnzwnv0r2me8q
title: "PR #1006 A4: no golden for /api/recent or /api/rollup"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t2ybeg2s4q1rhbq61nap63
hold: null
hold_until: null
created_at: 2026-12-02T00:37:18.746Z
updated_at: 2026-12-02T00:37:23.771Z
started_at: 2026-12-02T00:37:23.771Z
---
tests/test_cli_inventory_moved_golden.py:51-56. Fix: add --api /api/rollup (moved on every rollup read, including the unpinned fallback) and --api /api/recent (closed) to the golden driver; cite the golden in those parity rows. Severity: Low. PR #1006, review A: https://github.com/jlevy/metabrowser/pull/1006#issuecomment-7330731870
