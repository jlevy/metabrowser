---
type: is
id: is-01mb4r105mpjf0qacgtg06snwr
title: "PR #1342 A6: Fix key-collision container-over-scalar overwrite in structured/parser.py json_safe_tree"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
review: null
created_at: 2026-12-31T00:29:31.699Z
updated_at: 2026-12-31T01:12:16.489Z
started_at: 2026-12-31T00:29:33.811Z
closed_at: 2026-12-31T01:12:16.489Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review A (A6 Medium). structured/parser.py:173-186: track pending mapping children in a dict keyed by safe_key so later scalar overwrites earlier container.
