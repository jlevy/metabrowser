---
type: is
id: is-01m8t2ycw5j5k0t806pckb1dn7
title: "PR #1006 A3: structural test restates the source; walk test duplicates the golden"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t2ybeg2s4q1rhbq61nap63
hold: null
hold_until: null
created_at: 2026-12-02T00:37:18.341Z
updated_at: 2026-12-02T01:10:05.517Z
started_at: 2026-12-02T00:37:23.451Z
closed_at: 2026-12-02T01:10:05.517Z
close_reason: "A3 fixed in 9b5c16f8: structural and duplicate walk tests removed; --walk pinned in the golden for both outcomes"
resolution: null
duplicate_of: null
---
tests/test_inventory_moved.py:337-365. Fix: delete the structural test and its citation in arch-server-and-content.md; pin --walk with inventory_unavailable, preferably as a golden block. Severity: Low. PR #1006, review A: https://github.com/jlevy/metabrowser/pull/1006#issuecomment-7330731870
