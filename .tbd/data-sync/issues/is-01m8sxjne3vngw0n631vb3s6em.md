---
type: is
id: is-01m8sxjne3vngw0n631vb3s6em
title: "PR #1003 A19: Consider deleting GroupedTreeQuery after 0.2"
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
created_at: 2026-12-01T23:03:31.011Z
updated_at: 2026-12-01T23:15:23.181Z
started_at: 2026-12-01T23:03:35.647Z
closed_at: 2026-12-01T23:15:23.181Z
close_reason: "A19: fixed in `b506e5f46`: step 0.3 (`mb-r6b0`) measures Group by as `filtered_tree` queries in one read against one `grouped_tree` on the tree `MAX_TREE_GROUPS`'s measurement used. It deletes `GroupedTreeQuery` if the difference is within that spread, and records the figures either way."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A19, severity Suggestion. contract.py:1106-1124. Decide by measurement in the filtered/grouped step.
