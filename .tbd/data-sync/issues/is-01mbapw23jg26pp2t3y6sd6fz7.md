---
type: is
id: is-01mbapw23jg26pp2t3y6sd6fz7
title: "PR #1463 E6: raw_file ignores additional Accept-Encoding headers and _accepts_encoding treats malformed/out-of-range q= weights as 1.0"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:47.857Z
updated_at: 2027-01-02T09:45:39.775Z
closed_at: 2027-01-02T09:45:39.775Z
close_reason: "Fixed finding E6 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review E (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588931616)
Severity: Medium
Locations: server.py:5807-5841,6008
