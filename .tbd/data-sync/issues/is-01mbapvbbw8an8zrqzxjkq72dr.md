---
type: is
id: is-01mbapvbbw8an8zrqzxjkq72dr
title: "PR #1463 C1: CPU-time budget bypassed by zero-output frames in zstd/gzip and undercounted in bzip2/xz"
kind: bug
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:24.571Z
updated_at: 2027-01-02T09:45:32.230Z
closed_at: 2027-01-02T09:45:32.230Z
close_reason: "Fixed finding C1 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review C (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588771882)
Severity: High
Locations: gz_io.py:169-208,258-295,456-515
