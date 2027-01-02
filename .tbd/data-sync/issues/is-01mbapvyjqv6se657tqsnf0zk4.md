---
type: is
id: is-01mbapvyjqv6se657tqsnf0zk4
title: "PR #1463 E5: FilesystemDirectoryReader converts ArtifactCompressionError/limit/timeout errors into HTTP 404 ContentUnavailableError"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:44.245Z
updated_at: 2027-01-02T09:45:39.392Z
closed_at: 2027-01-02T09:45:39.392Z
close_reason: "Fixed finding E5 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review E (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588931616)
Severity: Medium
Locations: filesystem_directory.py:139-185, gz_io.py:109-133
