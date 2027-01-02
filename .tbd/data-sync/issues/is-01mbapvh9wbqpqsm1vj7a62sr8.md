---
type: is
id: is-01mbapvh9wbqpqsm1vj7a62sr8
title: "PR #1463 C6: check_plugin_deps over-broadly maps any backports.* import to backports-zstd and misses bare import_module calls"
kind: bug
status: closed
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:30.647Z
updated_at: 2027-01-02T09:45:34.142Z
closed_at: 2027-01-02T09:45:34.142Z
close_reason: "Fixed finding C6 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review C (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588771882)
Severity: Low
Locations: devtools/check_plugin_deps.py:61-63,92-104,148-150
