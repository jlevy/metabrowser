---
type: is
id: is-01mba02sw2khs1acyzkxr6pteg
title: "PR #1439 A2: Prevent .table-view .data-grid CSS rules from leaking onto .structured-subtable inside .table-record"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-41f61b70@spud10.local
labels: []
dependencies: []
parent_id: is-01mb9yyjbs9ex8y0nff34dsj8q
hold: null
hold_until: null
review: null
created_at: 2027-01-02T01:26:31.548Z
updated_at: 2027-01-02T01:46:15.004Z
started_at: 2027-01-02T01:26:41.705Z
closed_at: 2027-01-02T01:46:15.004Z
close_reason: "Fixed in 1346d751bde5152557e8c7e068451eeb105708c1 on PR #1439; verified locally and in GitHub CI (22/22 checks green)."
resolution: null
duplicate_of: null
---
PR #1439 Review A (https://github.com/jlevy/metabrowser/pull/1439#pullrequestreview-6587226648) finding A2 [Medium]. Locations: src/metabrowser/builtin_plugins/table/styles.css:194,257,319; src/metabrowser/static/structured-tree.css:263-274. Scope main-grid rules in table/styles.css to .table-view .table-scroll > .data-grid and declare explicit table-layout/cell specificity on .structured-subtable.
