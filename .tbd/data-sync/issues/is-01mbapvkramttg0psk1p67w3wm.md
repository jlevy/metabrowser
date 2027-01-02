---
type: is
id: is-01mbapvkramttg0psk1p67w3wm
title: "PR #1463 D2: Retiring agent-thread forces /api/file to eagerly decompress, JSON-parse, and transmit entire Codex .jsonl.zst rollouts before Session mounts"
kind: bug
status: closed
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
review: null
created_at: 2027-01-02T08:04:33.161Z
updated_at: 2027-01-02T09:45:34.888Z
closed_at: 2027-01-02T09:45:34.888Z
close_reason: "Fixed finding D2 on PR #1463 in e56109fa3 (head 29864afd8; CI runs 53279088584 & 53279088570 green)."
resolution: null
duplicate_of: null
---
PR #1463 Review D (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588848719)
Severity: High
Locations: agents/manifest.toml, server.py:4674-4719, jsonl_view.py:73-102
