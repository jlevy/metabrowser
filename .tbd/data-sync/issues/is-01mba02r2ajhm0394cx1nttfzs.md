---
type: is
id: is-01mba02r2ajhm0394cx1nttfzs
title: "PR #1439 A1: Align root record_table_pointer with RFC 6901 empty string and replace truthiness checks"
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
created_at: 2027-01-02T01:26:29.705Z
updated_at: 2027-01-02T01:46:14.994Z
started_at: 2027-01-02T01:26:40.428Z
closed_at: 2027-01-02T01:46:14.994Z
close_reason: "Fixed in 1346d751bde5152557e8c7e068451eeb105708c1 on PR #1439; verified locally and in GitHub CI (22/22 checks green)."
resolution: null
duplicate_of: null
---
PR #1439 Review A (https://github.com/jlevy/metabrowser/pull/1439#pullrequestreview-6587226648) finding A1 [Medium]. Locations: src/metabrowser/static/structured-node-table.js:263,1084-1099,1135; src/metabrowser/builtin_plugins/softschema/index.js:467-474; docs/plugin-sdk-reference.md:791-792. Standardize root record_table_pointer on RFC 6901 '' instead of '/', replace pointer truthiness checks with explicit string checks, and document the root pointer contract.
