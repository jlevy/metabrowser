---
type: is
id: is-01mbapvcqa9xttv43sg7x8xqjv
title: "PR #1463 C2: /raw Content-Encoding passthrough stays enabled under --untrusted, bypassing server-side decompression bounds"
kind: bug
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:25.956Z
updated_at: 2027-01-02T09:45:32.618Z
closed_at: 2027-01-02T09:45:32.618Z
close_reason: "Fixed finding C2 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review C (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588771882)
Severity: High
Locations: server.py:6018-6078, gz_io.py:609-623
