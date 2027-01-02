---
type: is
id: is-01mbapvs9v88c6pm3zfgygtjk6
title: "PR #1463 D7: agents/catalog charges SUMMARY_PASS_BUDGET_BYTES against compressed disk bytes and claude.summarize double-decompresses via _origin_of"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:38.840Z
updated_at: 2027-01-02T09:45:36.799Z
closed_at: 2027-01-02T09:45:36.799Z
close_reason: "Fixed finding D7 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: Medium
Locations: agents/catalog.py:422-446, agents/claude.py:349-407
