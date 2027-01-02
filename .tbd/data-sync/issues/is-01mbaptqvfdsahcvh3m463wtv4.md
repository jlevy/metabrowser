---
type: is
id: is-01mbaptqvfdsahcvh3m463wtv4
title: "PR #1463 A5: Valid Zstd file can exceed HTTP RFC 9659 8 MiB decoder window"
kind: bug
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:04.590Z
updated_at: 2027-01-02T09:45:25.285Z
closed_at: 2027-01-02T09:45:25.285Z
close_reason: "Fixed finding A5 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review A (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588696493)
Severity: High
Locations: gz_io.py:613-621, server.py:6010-6023
