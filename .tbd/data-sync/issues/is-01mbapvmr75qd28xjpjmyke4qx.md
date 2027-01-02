---
type: is
id: is-01mbapvmr75qd28xjpjmyke4qx
title: "PR #1463 D3: Redundant decompression opens on /api/file and /api/kpress/render from eager ctx.head evaluation and unshared FileContext/HTML sniff reads"
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
created_at: 2027-01-02T08:04:34.179Z
updated_at: 2027-01-02T08:04:34.179Z
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: Medium
Locations: plugin_loader/classify.py:270-272, server.py:4741-4859,5292-5377,5630-5642, html/detect.py:67-79
