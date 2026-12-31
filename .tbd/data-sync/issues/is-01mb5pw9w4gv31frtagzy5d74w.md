---
type: is
id: is-01mb5pw9w4gv31frtagzy5d74w
title: "PR #1363 B2: Harden _read_external_markdown_body() with dir_fd/O_NOFOLLOW/.md checks and validate SQLite paths in _load()"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
review: null
created_at: 2026-12-31T09:28:43.651Z
updated_at: 2026-12-31T21:34:42.228Z
started_at: 2026-12-31T09:28:51.764Z
closed_at: 2026-12-31T21:34:42.228Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
Med B2 (6572163655): source.py:132-166 dir-symlink TOCTOU & hidden/non-.md files; indexer.py:1400-1565 unvalidated SQLite paths.
