---
type: is
id: is-01mbapw3qgh8m6bssf2vw1zcew
title: "PR #1463 E7: _BoundedCompressedReader fails valid gzip streams on short-read raw sources and constructor errors leak source and crash __del__"
kind: bug
status: closed
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:49.515Z
updated_at: 2027-01-02T09:45:40.163Z
closed_at: 2027-01-02T09:45:40.163Z
close_reason: "Fixed finding E7 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review E (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588931616)
Severity: Low
Locations: gz_io.py:181-219,222-305,389-419,522-526
