---
type: is
id: is-01mba2wyj8j8xeyvjtccw9v4s3
title: "PR #1441 A10: Harden _load() cross-table checks for kind=other and exact UTF-8 boundary slicing in relative_schema_pointer"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:15:45.478Z
updated_at: 2027-01-02T03:10:29.916Z
started_at: 2027-01-02T02:15:54.365Z
closed_at: 2027-01-02T03:10:29.916Z
close_reason: "Fixed A10 in 184aac13c: enforce strict _load() cross-table checks and exact UTF-8 boundary slicing in relative_schema_pointer(); confirmed by test_deterministic_extra_problems_no_frozen_scan_mutation_and_load_cross_table_hardening and test_offer_scanner_edge_cases_utf8_pointer_boundary_and_pinned_alignment"
resolution: null
duplicate_of: null
---
Severity: Low (suggestion). PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Locations: src/metabrowser/builtin_plugins/softschema/indexer.py:2345-2380 and offer.py:1091,1123. Validate records/schemas path sets against files table in _load() and trim only split trailing UTF-8 sequences at POINTER_BYTES.
