---
type: is
id: is-01mba2v6794abe26aqne80jxb4
title: "PR #1441 A5: Merging prior_admitted_stamps into _LocalReader._prior_stamps drops hidden schemas from unscanned records"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:14:47.692Z
updated_at: 2027-01-02T03:10:27.772Z
started_at: 2027-01-02T02:14:58.991Z
closed_at: 2027-01-02T03:10:27.772Z
close_reason: "Fixed A5 in 184aac13c: keep _prior_admitted_stamps separate from _prior_stamps in _LocalReader; confirmed by test_previously_unscanned_record_discovers_hidden_schema_and_exact_reused_count"
resolution: null
duplicate_of: null
---
Severity: High. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:1027-1028,1112-1115,1348-1354. Store _prior_admitted_stamps separately from _prior_stamps so _discover_explicit_schemas and on_listed use only actually scanned stamps.
