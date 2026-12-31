---
type: is
id: is-01mb4r12dfgw5hjken48tzksct
title: "PR #1342 A7, C1, D4: Direct pointer resolution, surrogate key filtering, and dict fast-path in records.py"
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
created_at: 2026-12-31T00:29:33.997Z
updated_at: 2026-12-31T01:12:16.502Z
started_at: 2026-12-31T00:29:35.624Z
closed_at: 2026-12-31T01:12:16.502Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review A (A7 Medium), Review C (C1 High), Review D (D4 Low). structured/records.py:866-924: direct pointer walk in _resolve_wrapped_list, skip unpaired UTF-16 surrogate mapping keys, and dict fast-path in _is_wrapped_list.
