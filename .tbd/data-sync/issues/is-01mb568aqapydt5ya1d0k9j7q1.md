---
type: is
id: is-01mb568aqapydt5ya1d0k9j7q1
title: Bind release evidence and publication to the approved commit
kind: bug
status: in_progress
priority: 1
version: 5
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
updated_at: 2026-12-31T07:15:43.849Z
started_at: 2026-12-31T05:09:31.680Z
---
A10 and A11. Validate candidate files and artifact identity at the resolved commit. Reject unrelated rehearsals for both products.

## Notes

A12 records verified PyPI state and probe arguments. A13 separates pre-tag and post-publication checks. C2 binds ancestry to the explicit remote main ref across release and rehearsal helpers.
