---
type: is
id: is-01mbapvt7sraver3fj97j6feyv
title: "PR #1463 D8: langForPath allocates three temporary arrays per call and renderTreeNodes looks up codec metadata twice per compressed row"
kind: bug
status: closed
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:39.800Z
updated_at: 2027-01-02T09:45:37.245Z
closed_at: 2027-01-02T09:45:37.245Z
close_reason: "Fixed finding D8 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: Low
Locations: plugin-sdk-views.js:3588-3608, app.js:2456-2469
