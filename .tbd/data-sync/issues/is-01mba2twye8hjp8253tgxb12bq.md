---
type: is
id: is-01mba2twye8hjp8253tgxb12bq
title: "PR #1441 A4: Schemas-first sets all_schemas_complete=True despite pass-1 schema file_too_large/file_unreadable"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
created_at: 2027-01-02T02:14:38.285Z
updated_at: 2027-01-02T02:14:46.878Z
started_at: 2027-01-02T02:14:46.871Z
---
Severity: High. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:802. Require no pass-1 schema file_too_large/file_unreadable problems before setting all_schemas_complete=True.
