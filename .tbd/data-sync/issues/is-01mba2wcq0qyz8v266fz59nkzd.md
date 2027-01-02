---
type: is
id: is-01mba2wcq0qyz8v266fz59nkzd
title: "PR #1441 A8: Non-deterministic extra_problems ordering and _known_other_stamps mutation on frozen CollectionScan"
kind: bug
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
created_at: 2027-01-02T02:15:27.196Z
updated_at: 2027-01-02T03:10:29.012Z
started_at: 2027-01-02T02:15:36.780Z
closed_at: 2027-01-02T03:10:29.012Z
close_reason: "Fixed A8 in 184aac13c: sort extra_problems by (path, code) and remove _known_other_stamps mutation on frozen CollectionScan; confirmed by test_deterministic_extra_problems_no_frozen_scan_mutation_and_load_cross_table_hardening"
resolution: null
duplicate_of: null
---
Severity: Low. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:788-791,1810,2425. Sort extra_problems by (path, code) and remove undeclared _known_other_stamps attribute.
