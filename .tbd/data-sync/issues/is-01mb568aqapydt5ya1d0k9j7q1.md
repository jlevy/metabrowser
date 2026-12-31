---
type: is
id: is-01mb568aqapydt5ya1d0k9j7q1
title: Bind release evidence and publication to the approved commit
kind: bug
status: in_progress
priority: 1
version: 4
spec_path: TODO.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1356
    at: 2026-12-31T05:24:19.677Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
hold: null
hold_until: null
created_at: 2026-12-31T04:38:11.944Z
updated_at: 2026-12-31T07:03:57.858Z
started_at: 2026-12-31T05:09:31.680Z
---
A10 and A11. Validate candidate files and artifact identity at the resolved commit. Reject unrelated rehearsals for both products.

## Notes

A12 separates the initial and verified PyPI states and records the scoped cutoff in smoke evidence. A13 aligns the pre-tag and post-publication checks by product.
