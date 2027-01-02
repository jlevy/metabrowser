---
type: is
id: is-01mbagnxdfp15qry39aagzekqr
title: "PR #1461 A1: disposeTree(container) falls through to _activeTreeHandle and destroys active Tree view"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-1971732f@spud10.local
labels: []
dependencies: []
parent_id: is-01mbafm5xf08v4s7kwqdk5fbmt
hold: null
hold_until: null
review: null
created_at: 2027-01-02T06:16:34.987Z
updated_at: 2027-01-02T07:22:57.775Z
started_at: 2027-01-02T06:16:56.426Z
closed_at: 2027-01-02T07:22:57.775Z
close_reason: "Fixed in commit 75edff84f1dd47b41f15f416cd00072628ef57d2 (PR #1461 Review A); verified by targeted DOM/pytest/golden regression tests and 24/24 green CI checks."
resolution: null
duplicate_of: null
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A1 (High). Location: src/metabrowser/builtin_plugins/structured/index.js:486-496, view-composition.js:1265-1270, tests/dom/structured-tree-copy-yaml-session.js:269-280. Remove unsafe _activeTreeHandle fallback so disposing a container never tears down another live Tree view; add regression test for view-composition teardown sequence and unregistered/parse_error container disposal.
