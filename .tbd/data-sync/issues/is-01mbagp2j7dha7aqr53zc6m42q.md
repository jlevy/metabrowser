---
type: is
id: is-01mbagp2j7dha7aqr53zc6m42q
title: "PR #1461 A5: renderTree lacks per-container mount sequence guard across async awaits"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-1971732f@spud10.local
labels: []
dependencies: []
parent_id: is-01mbafm5xf08v4s7kwqdk5fbmt
hold: null
hold_until: null
created_at: 2027-01-02T06:16:40.259Z
updated_at: 2027-01-02T06:16:59.957Z
started_at: 2027-01-02T06:16:59.955Z
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A5 (Medium). Location: src/metabrowser/builtin_plugins/structured/index.js:336-484. Add per-container monotonic mount sequence WeakMap incremented on renderTree entry and disposeTree(container), checked after every await; audit sibling async renders; add overlapping slow-then-fast DOM regression test.
