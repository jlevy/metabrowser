---
type: is
id: is-01mbapttxx2jbqweyw1wjm7aqp
title: "PR #1463 A9: Valid XZ 4-byte NUL stream padding is rejected as damage"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:07.740Z
updated_at: 2027-01-02T09:45:26.882Z
closed_at: 2027-01-02T09:45:26.882Z
close_reason: "Fixed finding A9 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review A (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588696493)
Severity: Medium
Locations: gz_io.py:456-474, test_compression_transparency.py:151-163
