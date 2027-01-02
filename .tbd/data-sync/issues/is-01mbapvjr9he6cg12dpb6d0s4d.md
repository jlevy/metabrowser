---
type: is
id: is-01mbapvjr9he6cg12dpb6d0s4d
title: "PR #1463 D1: /raw identity branch decompresses cold requests twice and omits ETag, 304, Cache-Control, Content-Length, and root callback cleanup"
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
created_at: 2027-01-02T08:04:32.136Z
updated_at: 2027-01-02T08:04:32.136Z
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: High
Locations: server.py:6078-6110, gz_io.py:701-718
