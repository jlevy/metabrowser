---
type: is
id: is-01mahwxx0h7yx22z5crc38ymjw
title: Handle HTTP 409 future_format explicitly in macOS RepositoryCache.swift
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
review: null
created_at: 2026-12-23T16:49:38.831Z
updated_at: 2026-12-24T02:25:31.016Z
closed_at: 2026-12-24T02:25:31.016Z
close_reason: "Merged in Phase 3 formal stack #1180 (#1177, #1178, #1179) -> origin/main bf2e9ef"
resolution: null
duplicate_of: null
---
apps/macos/Sources/ShellCore/.../RepositoryCache.swift:60-85 queries /api/cache/sources and collapses HTTP 409 code == "future_format" into .unknown, falling back to a clone prompt. Decode future_format explicitly and surface actionable CLI-upgrade guidance pointing to Help > Check Setup.
