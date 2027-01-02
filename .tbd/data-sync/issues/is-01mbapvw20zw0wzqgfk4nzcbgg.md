---
type: is
id: is-01mbapvw20zw0wzqgfk4nzcbgg
title: "PR #1463 E2: _BoundedDecompressorReader.readinto and _BoundedStreamReader.readinto enforce conflicting max_output_bytes contracts across codecs"
kind: bug
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:41.663Z
updated_at: 2027-01-02T09:45:38.246Z
closed_at: 2027-01-02T09:45:38.246Z
close_reason: "Fixed finding E2 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review E (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588931616)
Severity: High
Locations: gz_io.py:278-295,485-520,817-833
