---
type: is
id: is-01mba2wqe4bt67ba8a0hd8ch5c
title: "PR #1441 A9: Align pinned_index.py BOM handling and >64 KiB JSON/YAML pointer extraction"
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
created_at: 2027-01-02T02:15:38.174Z
updated_at: 2027-01-02T03:10:29.510Z
started_at: 2027-01-02T02:15:44.645Z
closed_at: 2027-01-02T03:10:29.510Z
close_reason: "Fixed A9 in 184aac13c: align pinned_index.py BOM handling and >64 KiB JSON/YAML schema pointer extraction; confirmed by test_offer_scanner_edge_cases_utf8_pointer_boundary_and_pinned_alignment"
resolution: null
duplicate_of: null
---
Severity: Low (suggestion). PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/pinned_index.py:237-252. Pass window.data directly to offer.has_schema_marker and align >64 KiB JSON/YAML pointer reads with offer._schema_pointer.
