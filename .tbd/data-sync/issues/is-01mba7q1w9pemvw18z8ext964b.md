---
type: is
id: is-01mba7q1w9pemvw18z8ext964b
title: "PR #1441 B2: Admitted non-SoftSchema files diverge between cold scan and SQLite restart (generation, _known_stamps, other_stamps, byte budget)"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-f5ffb02f@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:39:55.143Z
updated_at: 2027-01-02T04:20:09.909Z
started_at: 2027-01-02T03:40:10.242Z
closed_at: 2027-01-02T04:20:09.909Z
close_reason: "Fixed in 95495510d: added files.kind='plain' symmetry across cold scan, _save(), and _load(); confirmed by test_admitted_non_softschema_files_preserve_cold_warm_restart_parity"
resolution: null
duplicate_of: null
---
Severity: High. PR #1441 Review B (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587806403). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:583-591,1899-1913,2396-2399,2623-2625. Distinguish scanned non-SoftSchema files (kind='plain') from sniff-excluded other_stamps (kind='other') symmetrically across cold scan, _save(), and _load().
