---
type: is
id: is-01mbabejtkar9haxxkc86wdadt
title: "PR #1441 C1: Case-sensitive DENIED_POINTER_DIRS bypass on case-insensitive filesystems"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-d62e9e78@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
created_at: 2027-01-02T04:45:11.888Z
updated_at: 2027-01-02T04:45:24.324Z
started_at: 2027-01-02T04:45:24.321Z
---
Security Review C (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6588087358), Medium. Location: src/metabrowser/builtin_plugins/softschema/offer.py:121-123 (pointer_enters_denied_dir). Normalize case with part.lower() in DENIED_POINTER_DIRS and add regression tests for uppercase/mixed-case schema pointers and SQLite body_external=1 paths.
