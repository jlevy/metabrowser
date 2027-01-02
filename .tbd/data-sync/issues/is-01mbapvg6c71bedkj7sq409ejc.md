---
type: is
id: is-01mbapvg6c71bedkj7sq409ejc
title: "PR #1463 C5: _read_artifact_text_chunk speculative tail probe swallows ArtifactDecompressionTimeoutError and binary/sidekick maps 504 to 404"
kind: bug
status: closed
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:29.509Z
updated_at: 2027-01-02T09:45:33.765Z
closed_at: 2027-01-02T09:45:33.765Z
close_reason: "Fixed finding C5 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review C (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588771882)
Severity: Low
Locations: server.py:888-896, binary/sidekick.py:165-171
