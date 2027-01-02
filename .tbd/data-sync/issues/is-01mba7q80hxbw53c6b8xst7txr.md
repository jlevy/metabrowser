---
type: is
id: is-01mba7q80hxbw53c6b8xst7txr
title: "PR #1441 B5: _decode_utf8_prefix() drops schema pointers on BOM-prefixed >64 KiB YAML/MD with UTF-8 char split at byte 65536"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-f5ffb02f@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:40:01.424Z
updated_at: 2027-01-02T04:20:15.330Z
started_at: 2027-01-02T03:40:14.061Z
closed_at: 2027-01-02T04:20:15.330Z
close_reason: "Fixed in 95495510d: stripped UTF-8 BOM before strict utf-8 decoding in _decode_utf8_prefix(); confirmed by test_offer_scanner_edge_cases_utf8_pointer_boundary_and_pinned_alignment"
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1441 Review B (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587806403). Location: src/metabrowser/builtin_plugins/softschema/offer.py:1256-1272. Strip UTF-8 BOM before strict utf-8 decoding so exc.start/exc.end align with body.
