---
type: is
id: is-01m8skpg75k6ade0gc547my2e0
title: Filtered and grouped trees are complete or limited, never paged
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
labels: []
dependencies: []
parent_id: is-01m8skpf742kp874gwbn3yf6qf
created_at: 2026-12-01T20:10:50.981Z
updated_at: 2026-12-01T20:10:50.981Z
---
Delete filtered and grouped paging, the filtered-page memo, grouped page assembly, and grouped_tree_admission (port d4b11b248 from claude/mb-groundwork-3-contract-filters without rejects_symlinks). Confirm no route returns such a continuation; delete contract fields no consumer reads. Plan step 0.2.
