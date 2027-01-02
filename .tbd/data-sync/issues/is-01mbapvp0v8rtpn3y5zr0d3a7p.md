---
type: is
id: is-01mbapvp0v8rtpn3y5zr0d3a7p
title: "PR #1463 D4: _read_artifact_text_chunk speculative tail probe is unmeasured and decompresses 4x-512x requested bytes including on offset > 0"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:35.479Z
updated_at: 2027-01-02T09:45:35.652Z
closed_at: 2027-01-02T09:45:35.652Z
close_reason: "Fixed finding D4 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: Medium
Locations: server.py:843-901
