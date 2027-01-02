---
type: is
id: is-01mba7q9z0p0wjp2btaxqs1ctp
title: "PR #1441 B6: Node-capped JSON cell metadata edge cases in source.py:cells_for()"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-f5ffb02f@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:40:03.422Z
updated_at: 2027-01-02T04:20:16.694Z
started_at: 2027-01-02T03:40:15.313Z
closed_at: 2027-01-02T04:20:16.694Z
close_reason: "Fixed in 95495510d: fixed node-capped cell metadata in source.py:cells_for(); confirmed by test_bounded_json_grid_preview_escaped_markers_and_large_record_describe"
resolution: null
duplicate_of: null
---
Severity: Low. PR #1441 Review B (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587806403). Location: src/metabrowser/builtin_plugins/softschema/source.py:750-764. Emit truncated:True instead of node-capped length when max_chars is None and both node/byte caps trigger; emit bare encoded when max_chars >= len(encoded) returns untruncated text.
