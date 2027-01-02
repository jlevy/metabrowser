---
type: is
id: is-01mbagp3k47xa6mxvy5ky917yv
title: "PR #1461 A6: mid-read filesystem replacement TOCTOU on cache miss in structured _parse"
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-1971732f@spud10.local
labels: []
dependencies: []
parent_id: is-01mbafm5xf08v4s7kwqdk5fbmt
hold: null
hold_until: null
created_at: 2027-01-02T06:16:41.315Z
updated_at: 2027-01-02T06:17:01.099Z
started_at: 2027-01-02T06:17:01.095Z
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A6 (Low). Location: src/metabrowser/builtin_plugins/structured/__init__.py:181-205,293-315. Re-verify resolve_content(ref.identity) after read_content_window for filesystem refs (matching nodes_route.py:557-562) and return 409 without caching on replacement; add focused regression test.
