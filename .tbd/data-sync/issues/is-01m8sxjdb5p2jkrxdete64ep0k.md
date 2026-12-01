---
type: is
id: is-01m8sxjdb5p2jkrxdete64ep0k
title: "PR #1003 A2: G15 is not needed for correctness, because U2 answers the preset tallies"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:22.725Z
updated_at: 2026-12-01T23:03:35.613Z
started_at: 2026-12-01T23:03:35.613Z
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A2, severity Medium. plan:197, :199, :237, :373, :447-454; file_type_filters.py:290-311. Fix: drop G15 from the need columns (a Phase 2 cost item); Phase 0 changes NavigationQuery.presets to registry group ids.
