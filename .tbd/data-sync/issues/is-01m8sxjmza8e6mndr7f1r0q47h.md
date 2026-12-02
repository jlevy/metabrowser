---
type: is
id: is-01m8sxjmza8e6mndr7f1r0q47h
title: "PR #1003 A18: Strengthen Open Question 2 (the dominant key, U10)"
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
created_at: 2026-12-01T23:03:30.538Z
updated_at: 2026-12-01T23:15:22.880Z
started_at: 2026-12-01T23:03:35.645Z
closed_at: 2026-12-01T23:15:22.880Z
close_reason: "A18: fixed in `b506e5f46` per maintainer decision 3: U10 stays parked, and under fdu the treemap drops per-folder colouring. This is an accepted difference with its consequence stated: every folder node's `dominant_ext` is empty, so a solid folder's cell draws with no type colour, and equal-sized folders no longer group by type. The Python provider keeps both. Open Question 2 is removed."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A18, severity Suggestion. treemap-layout.js:244, :257; inventory_rollup.py:364. Maintainer decision 3: drop per-folder treemap colouring under fdu; an accepted difference.
