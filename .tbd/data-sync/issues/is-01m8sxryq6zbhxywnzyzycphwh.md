---
type: is
id: is-01m8sxryq6zbhxywnzyzycphwh
title: Type groups hold files only, symlinks get their own Group by group, and presets are registry group ids
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8sxrzf7yck7wbyerdgj3z1z
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T23:06:57.126Z
updated_at: 2026-12-02T00:29:47.643Z
started_at: 2026-12-01T23:10:54.352Z
---
Plan step 0.4, maintainer decision 2 of 2026-12-01 (fdu's rule: only a file has a classification). InventoryFilter.type_group holds the files the registry classifies into the group, Other the files it does not recognize and no symlink (contract.py InventoryFilter; python_inventory.py _filter_matches and _group_type_id, _OTHER_GROUP). Group by type lists the symlinks the filter keeps in a group of their own, after Other, with its own count, so every kept entry lands in exactly one group (tree_groups.py). NavigationQuery.presets becomes registry group ids instead of (id, values) pairs (server.py navigation query; FILTER_TYPE_PRESETS in file_type_filters.py is already built from groups). Under fdu: U2 group_ids, kinds=[symlink] (U3 strict half), one summary per preset group. Changelog fragment; read the cli-api-tree-groups golden diff; update the Consumer Mapping. Review A2, A3 on #1003.
