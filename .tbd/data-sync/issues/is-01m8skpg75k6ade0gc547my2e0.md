---
type: is
id: is-01m8skpg75k6ade0gc547my2e0
title: Filtered and grouped trees are complete or limited, never paged
kind: task
status: in_progress
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8sxryq6zbhxywnzyzycphwh
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T20:10:50.981Z
updated_at: 2026-12-02T00:29:47.637Z
started_at: 2026-12-01T23:10:54.330Z
---
Plan step 0.3. Delete filtered and grouped tree paging, the filtered-page memo, grouped page assembly, and grouped_tree_admission, ported from claude/mb-groundwork-3-contract-filters (d4b11b248) without its rejects_symlinks routing. Confirm first that no route returns such a continuation to a client. Then measure Group by as one filtered_tree query per group in one read against one grouped_tree, on the tree the measurement beside MAX_TREE_GROUPS (contract.py) used; delete GroupedTreeQuery and its bound if the difference is within that measurement's spread (review A19 on #1003), and record the figures beside the decision either way. Delete any contract field no consumer reads. Update the Consumer Mapping in arch-inventory-provider.md. Needs nothing from fdu.
