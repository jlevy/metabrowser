---
type: is
id: is-01m8x5j9q0vbmeezgx5nj06qkc
title: Ship standalone nosniff protection for data-hook responses
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8bfx06xz0wsd6rvtr586jbg
hold: null
hold_until: null
created_at: 2026-12-03T05:20:50.911Z
updated_at: 2026-12-03T05:22:35.169Z
started_at: 2026-12-03T05:22:35.168Z
---
Extract only public PR #947 commits 98114e57a4af08fa7ee209ee2cddb73b8fd1b764 and ff57c89f99b64b7f7d07ad519f63c5595309f637 onto current main as one independent focused fix. The host sets X-Content-Type-Options: nosniff on data-hook responses while preserving existing streaming bodies, 304 responses, compressed diff headers, verified GitHub headers, plugin CSP, and headerless ASGI responses. Include the reviewed regression tests, plugin/security documentation, and CLI changelog fragment. Keep the broader mb-x1j5 response-header policy and its inventory/worker transport work open; do not modify or merge original PR #947 or its stack.
