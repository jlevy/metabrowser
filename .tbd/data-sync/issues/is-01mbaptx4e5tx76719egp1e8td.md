---
type: is
id: is-01mbaptx4e5tx76719egp1e8td
title: "PR #1463 A11: JSONL size is measured after newline and text conversion"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:09.997Z
updated_at: 2027-01-02T09:45:27.641Z
closed_at: 2027-01-02T09:45:27.641Z
close_reason: "Fixed finding A11 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review A (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588696493)
Severity: Medium
Locations: server.py:4689-4693, jsonl_view.py:169-175, gz_io.py:826-833
