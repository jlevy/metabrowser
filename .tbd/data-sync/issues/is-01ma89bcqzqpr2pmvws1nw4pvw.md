---
type: is
id: is-01ma89bcqzqpr2pmvws1nw4pvw
title: "PR #1132 A13: Filter empty-string label names in project_pull_list_row"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-d2920dc1@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma89b1xfn3n4jd86d9s51qmr
hold: null
hold_until: null
review: null
created_at: 2026-12-19T23:14:19.518Z
updated_at: 2026-12-19T23:38:14.960Z
started_at: 2026-12-19T23:14:20.264Z
closed_at: 2026-12-19T23:38:14.960Z
close_reason: "Fixed in 804114ab8: filtered empty-string label names in project_pull_list_row; confirmed by test_project_pull_list_row_conforms_to_pull_request_summary."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pull_list.py:83, 211.
