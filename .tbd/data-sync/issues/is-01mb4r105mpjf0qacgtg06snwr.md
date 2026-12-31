---
type: is
id: is-01mb4r105mpjf0qacgtg06snwr
title: "PR #1342 A6: Fix key-collision container-over-scalar overwrite in structured/parser.py json_safe_tree"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
created_at: 2026-12-31T00:29:31.699Z
updated_at: 2026-12-31T00:29:33.813Z
started_at: 2026-12-31T00:29:33.811Z
---
Review A (A6 Medium). structured/parser.py:173-186: track pending mapping children in a dict keyed by safe_key so later scalar overwrites earlier container.
