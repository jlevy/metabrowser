---
type: is
id: is-01mbapvwy4j4t7y9yz16pw40ev
title: "PR #1463 E3: codec_for_name unwraps double-dot names with logical_ext == '.' bypassing archive and double-compression guards"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:42.563Z
updated_at: 2027-01-02T09:45:38.636Z
closed_at: 2027-01-02T09:45:38.636Z
close_reason: "Fixed finding E3 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review E (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588931616)
Severity: Medium
Locations: gz_io.py:667-691,766-769
