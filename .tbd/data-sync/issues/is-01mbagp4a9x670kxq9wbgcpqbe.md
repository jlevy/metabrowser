---
type: is
id: is-01mbagp4a9x670kxq9wbgcpqbe
title: "PR #1461 A7: remove dead AbortController fallback in renderTree"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-1971732f@spud10.local
labels: []
dependencies: []
parent_id: is-01mbafm5xf08v4s7kwqdk5fbmt
hold: null
hold_until: null
review: null
created_at: 2027-01-02T06:16:42.047Z
updated_at: 2027-01-02T07:22:58.062Z
started_at: 2027-01-02T06:17:01.817Z
closed_at: 2027-01-02T07:22:58.062Z
close_reason: "Fixed in commit 75edff84f1dd47b41f15f416cd00072628ef57d2 (PR #1461 Review A); verified by targeted DOM/pytest/golden regression tests and 24/24 green CI checks."
resolution: null
duplicate_of: null
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A7 (Low, Suggestion). Location: src/metabrowser/builtin_plugins/structured/index.js:414,450. Simplify directly to new AbortController() and copyController.signal.
