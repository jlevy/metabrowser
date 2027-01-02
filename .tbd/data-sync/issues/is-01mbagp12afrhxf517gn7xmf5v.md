---
type: is
id: is-01mbagp12afrhxf517gn7xmf5v
title: "PR #1461 A4: structured/__init__.py uses stale by-value STRUCTURED_PARSE_MAX_BYTES import in ETags and _parse"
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
created_at: 2027-01-02T06:16:38.725Z
updated_at: 2027-01-02T06:16:59.353Z
started_at: 2027-01-02T06:16:59.351Z
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A4 (Medium). Location: src/metabrowser/builtin_plugins/structured/__init__.py:49,195,229,294,297. Match nodes_route.py _parse_max_bytes() so ETags, _parse, and cache checks stay synchronized with runtime parser.STRUCTURED_PARSE_MAX_BYTES updates; add TestClient regression test.
