---
type: is
id: is-01mba2twye8hjp8253tgxb12bq
title: "PR #1441 A4: Schemas-first sets all_schemas_complete=True despite pass-1 schema file_too_large/file_unreadable"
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
created_at: 2027-01-02T02:14:38.285Z
updated_at: 2027-01-02T03:10:27.374Z
started_at: 2027-01-02T02:14:46.871Z
closed_at: 2027-01-02T03:10:27.374Z
close_reason: "Fixed A4 in 184aac13c: set all_schemas_complete=False on pass-1 schema file_too_large/file_unreadable; confirmed by test_schemas_first_keeps_fallback_unbound_when_earlier_schema_failed"
resolution: null
duplicate_of: null
---
Severity: High. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:802. Require no pass-1 schema file_too_large/file_unreadable problems before setting all_schemas_complete=True.
