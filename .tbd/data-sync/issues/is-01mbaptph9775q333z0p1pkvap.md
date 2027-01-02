---
type: is
id: is-01mbaptph9775q333z0p1pkvap
title: "PR #1463 A3: Binary PDFs and SQLite databases fall through to Bytes"
kind: bug
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:03.233Z
updated_at: 2027-01-02T09:45:24.500Z
closed_at: 2027-01-02T09:45:24.500Z
close_reason: "Fixed finding A3 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review A (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588696493)
Severity: High
Locations: content_sniff.py:125-140, server.py:4884-4892, test_compression_transparency.py:302-307
