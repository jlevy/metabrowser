---
type: is
id: is-01mbapvqb0ns30dh89z94jf482
title: "PR #1463 D5: Per-entry codec_for_name / ArtifactPath regression slows tree building and syntax_language_for_path"
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:36.831Z
updated_at: 2027-01-02T09:45:36.040Z
closed_at: 2027-01-02T09:45:36.040Z
close_reason: "Fixed finding D5 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: Medium
Locations: gz_io.py:667-691,724-797, tree.py:532,700-704, file_extensions.py:124-130
