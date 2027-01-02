---
type: is
id: is-01mbapvdw8mr9v5p1vksnb6n10
title: "PR #1463 C3: Per-request native decoder memory amplification with no explicit Zstd window_log_max or concurrency cap"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:27.143Z
updated_at: 2027-01-02T09:45:32.999Z
closed_at: 2027-01-02T09:45:32.999Z
close_reason: "Fixed finding C3 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review C (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588771882)
Severity: Medium
Locations: gz_io.py:55,372,578-583, server.py:6085-6109
