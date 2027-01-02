---
type: is
id: is-01mbapv7yx56mh4bvd1nrb02jw
title: "PR #1463 B4: Compression matrix skips gzip trailing-garbage rejection and check_plugin_deps mishandles relative import_module"
kind: bug
status: closed
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:21.084Z
updated_at: 2027-01-02T09:45:31.083Z
closed_at: 2027-01-02T09:45:31.083Z
close_reason: "Fixed finding B4 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review B (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588714943)
Severity: Low
Locations: tests/test_compression_transparency.py:194-200, devtools/check_plugin_deps.py:92-104
