---
type: is
id: is-01mbapvmr75qd28xjpjmyke4qx
title: "PR #1463 D3: Redundant decompression opens on /api/file and /api/kpress/render from eager ctx.head evaluation and unshared FileContext/HTML sniff reads"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:34.179Z
updated_at: 2027-01-02T09:45:35.266Z
closed_at: 2027-01-02T09:45:35.266Z
close_reason: "Fixed finding D3 on PR #1463 in e56109fa3, 29864afd8 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: Medium
Locations: plugin_loader/classify.py:270-272, server.py:4741-4859,5292-5377,5630-5642, html/detect.py:67-79
