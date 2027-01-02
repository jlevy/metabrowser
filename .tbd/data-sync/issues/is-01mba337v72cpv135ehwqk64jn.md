---
type: is
id: is-01mba337v72cpv135ehwqk64jn
title: "PR #1442 A3: Clarify docstring for incremental streaming budget refusal before trailing errors"
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-20c11f39@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:19:11.584Z
updated_at: 2027-01-02T03:00:23.134Z
started_at: 2027-01-02T02:19:54.618Z
closed_at: 2027-01-02T03:00:23.134Z
close_reason: "Fixed in 742102204: updated module and _load_c_fast docstrings in frontmatter_yaml.py to document incremental streaming budget short-circuiting; confirmed by test_c_first_streaming_budget_short_circuits_before_trailing_errors."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1442 Review A (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587445102). Location: src/metabrowser/frontmatter_yaml.py:34-40, 695-781. Document incremental streaming budget short-circuiting and pin in tests.
