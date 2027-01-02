---
type: is
id: is-01mbagp3k47xa6mxvy5ky917yv
title: "PR #1461 A6: mid-read filesystem replacement TOCTOU on cache miss in structured _parse"
kind: bug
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
created_at: 2027-01-02T06:16:41.315Z
updated_at: 2027-01-02T07:22:58.014Z
started_at: 2027-01-02T06:17:01.095Z
closed_at: 2027-01-02T07:22:58.014Z
close_reason: "Fixed in commit 75edff84f1dd47b41f15f416cd00072628ef57d2 (PR #1461 Review A); verified by targeted DOM/pytest/golden regression tests and 24/24 green CI checks."
resolution: null
duplicate_of: null
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A6 (Low). Location: src/metabrowser/builtin_plugins/structured/__init__.py:181-205,293-315. Re-verify resolve_content(ref.identity) after read_content_window for filesystem refs (matching nodes_route.py:557-562) and return 409 without caching on replacement; add focused regression test.
