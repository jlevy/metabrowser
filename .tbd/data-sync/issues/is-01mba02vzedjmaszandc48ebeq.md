---
type: is
id: is-01mba02vzedjmaszandc48ebeq
title: "PR #1439 A3: Add automated test coverage for mountStructuredNodeTable on-demand structured-tree.css loading"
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
created_at: 2027-01-02T01:26:33.708Z
updated_at: 2027-01-02T01:46:15.018Z
started_at: 2027-01-02T01:26:43.521Z
closed_at: 2027-01-02T01:46:15.018Z
close_reason: "Fixed in 1346d751bde5152557e8c7e068451eeb105708c1 on PR #1439; verified locally and in GitHub CI (22/22 checks green)."
resolution: null
duplicate_of: null
---
PR #1439 Review A (https://github.com/jlevy/metabrowser/pull/1439#pullrequestreview-6587226648) finding A3 [Medium]. Location: src/metabrowser/static/plugin-sdk-views.js:6746-6754. Verify mountStructuredNodeTable loads /static/structured-tree.css on demand, deduplicates with loadStructuredTree, and tolerates stylesheet load failure.
