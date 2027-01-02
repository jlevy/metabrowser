---
type: is
id: is-01mbapvxq9q9m9dzr4fth3bxw1
title: "PR #1463 E4: /api/file returns text_chunk with content_offset 0 on empty compressed files when offset > 0"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:43.368Z
updated_at: 2027-01-02T09:45:39.016Z
closed_at: 2027-01-02T09:45:39.016Z
close_reason: "Fixed finding E4 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review E (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588931616)
Severity: Medium
Locations: server.py:4656-4671,4793-4819
