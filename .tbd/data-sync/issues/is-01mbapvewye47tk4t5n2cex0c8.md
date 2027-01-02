---
type: is
id: is-01mbapvewye47tk4t5n2cex0c8
title: "PR #1463 C4: _attachment_disposition crashes on non-UTF-8 Linux filenames and leaves path separators, BiDi overrides, C1 controls, whitespace unsanitized"
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
created_at: 2027-01-02T08:04:28.187Z
updated_at: 2027-01-02T08:04:28.187Z
---
PR #1463 Review C (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588771882)
Severity: Medium
Locations: server.py:5849-5859,6068-6073,6103-6104
