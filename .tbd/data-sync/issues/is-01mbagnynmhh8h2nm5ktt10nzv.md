---
type: is
id: is-01mbagnynmhh8h2nm5ktt10nzv
title: "PR #1461 A2: load_structured_payload skips ref.lease.require_held() on 200 cache hits and post-serialization"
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
created_at: 2027-01-02T06:16:36.275Z
updated_at: 2027-01-02T07:22:57.852Z
started_at: 2027-01-02T06:16:57.936Z
closed_at: 2027-01-02T07:22:57.852Z
close_reason: "Fixed in commit 75edff84f1dd47b41f15f416cd00072628ef57d2 (PR #1461 Review A); verified by targeted DOM/pytest/golden regression tests and 24/24 green CI checks."
resolution: null
duplicate_of: null
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A2 (High). Location: src/metabrowser/builtin_plugins/structured/__init__.py:204,235,267-276, tests/test_structured_plugin.py:890-905. Enforce ref.lease.require_held() on 200 cache hits, post-serialization, and post-envelope encoding; audit sibling callers (records.py, nodes_route.py); add pinned-Git 409 regression tests for both default /parsed and ?projection=yaml.
