---
type: is
id: is-01mbapvrdgzafzcapyw5yxg0dk
title: "PR #1463 D6: _BoundedDecompressorReader.readinto and _BoundedStreamReader.readinto cause 3x-4x peak Python heap amplification"
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
created_at: 2027-01-02T08:04:37.934Z
updated_at: 2027-01-02T08:04:37.934Z
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: Medium
Locations: gz_io.py:518-525,297-313, server.py:4902-4907
