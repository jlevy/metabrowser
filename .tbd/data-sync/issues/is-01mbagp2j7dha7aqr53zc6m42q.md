---
type: is
id: is-01mbagp2j7dha7aqr53zc6m42q
title: "PR #1461 A5: renderTree lacks per-container mount sequence guard across async awaits"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-1971732f@spud10.local
labels: []
dependencies: []
parent_id: is-01mbafm5xf08v4s7kwqdk5fbmt
hold: null
hold_until: null
review: null
created_at: 2027-01-02T06:16:40.259Z
updated_at: 2027-01-02T07:22:57.986Z
started_at: 2027-01-02T06:16:59.955Z
closed_at: 2027-01-02T07:22:57.986Z
close_reason: "Fixed in commit 75edff84f1dd47b41f15f416cd00072628ef57d2 (PR #1461 Review A); verified by targeted DOM/pytest/golden regression tests and 24/24 green CI checks."
resolution: null
duplicate_of: null
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A5 (Medium). Location: src/metabrowser/builtin_plugins/structured/index.js:336-484. Add per-container monotonic mount sequence WeakMap incremented on renderTree entry and disposeTree(container), checked after every await; audit sibling async renders; add overlapping slow-then-fast DOM regression test.
