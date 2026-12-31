---
type: is
id: is-01mb4r0s6s8gmvcxhvkv5kf2vd
title: "PR #1342 A3: Make unknown_jsonl _json_safe iterative and enforce STRUCTURED_MAX_DEPTH"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
review: null
created_at: 2026-12-31T00:29:24.567Z
updated_at: 2026-12-31T01:12:16.324Z
started_at: 2026-12-31T00:29:27.324Z
closed_at: 2026-12-31T01:12:16.324Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review A (A3 High, https://github.com/jlevy/metabrowser/pull/1342#pullrequestreview-6567692027). unknown_jsonl/source.py:257-271, 905-918: iterative _json_safe and depth bound recording over-deep lines as _BadLine.
