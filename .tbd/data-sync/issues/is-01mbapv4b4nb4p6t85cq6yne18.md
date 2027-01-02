---
type: is
id: is-01mbapv4b4nb4p6t85cq6yne18
title: "PR #1463 B1: raw_file, api_kpress_render, and api_kpress_export return HTTP 413 instead of 504 on ArtifactDecompressionTimeoutError"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:17.379Z
updated_at: 2027-01-02T09:45:29.913Z
closed_at: 2027-01-02T09:45:29.913Z
close_reason: "Fixed finding B1 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review B (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588714943)
Severity: Medium
Locations: server.py:6085-6090,5316-5325,5642-5651, gz_io.py:124-136
