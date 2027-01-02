---
type: is
id: is-01mba3324y29kwg54d3smnmqns
title: "PR #1442 A2: keep_last_duplicate=True falsely rejects valid docs whose overwritten value exceeds max_expanded_size"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-20c11f39@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
created_at: 2027-01-02T02:19:05.646Z
updated_at: 2027-01-02T02:19:50.442Z
started_at: 2027-01-02T02:19:50.432Z
---
Severity: High. PR #1442 Review A (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587445102). Location: src/metabrowser/frontmatter_yaml.py:499-510, 695-781. Pass keep_last into _load_c_fast and fall back to pure ruamel when keep_last is True and remaining < 0 while doc_graph_size <= doc_budget.
