---
type: is
id: is-01mba2vjzdtzr2dwbf0ctck7yx
title: "PR #1441 A6: Truncated O(limit) JSON grid cells lack truncation cue and tooltip"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:15:00.813Z
updated_at: 2027-01-02T03:10:28.178Z
started_at: 2027-01-02T02:15:11.903Z
closed_at: 2027-01-02T03:10:28.178Z
close_reason: "Fixed A6 in 184aac13c: emit truncated: true in source.py and render .table-cut/tooltip in table-model.js/table-view.js; confirmed by test_bounded_json_grid_preview_escaped_markers_and_large_record_describe and table-view-session.js"
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Locations: src/metabrowser/builtin_plugins/softschema/source.py:741-753, src/metabrowser/builtin_plugins/table/table-model.js, table-view.js. Emit truncated: True on truncated text cells and render .table-cut ellipsis and tooltip.
