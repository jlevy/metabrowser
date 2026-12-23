---
type: is
id: is-01mahwxx0h7yx22z5crc38ymjw
title: Handle HTTP 409 future_format explicitly in macOS RepositoryCache.swift
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
created_at: 2026-12-23T16:49:38.831Z
updated_at: 2026-12-23T16:49:38.831Z
---
apps/macos/Sources/ShellCore/.../RepositoryCache.swift:60-85 queries /api/cache/sources and collapses HTTP 409 code == "future_format" into .unknown, falling back to a clone prompt. Decode future_format explicitly and surface actionable CLI-upgrade guidance pointing to Help > Check Setup.
