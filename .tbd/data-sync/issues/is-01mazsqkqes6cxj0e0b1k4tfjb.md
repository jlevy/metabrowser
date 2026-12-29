---
type: is
id: is-01mazsqkqes6cxj0e0b1k4tfjb
title: Plan and implement configurable Font Themes (SoftSchema JSON), local SHA-256 font cache, Noto preset, and Playground preset round-trip
kind: feature
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
created_at: 2026-12-29T02:23:09.036Z
updated_at: 2026-12-29T02:23:09.036Z
---
Plan spec drafted at artifact plan-2026-12-28-font-themes-and-cache.md (ready to land in docs/project/specs/active/plan-2026-12-28-font-themes-and-cache.md once the concurrent worktree session finishes). Covers SoftSchema-validated FontTheme/v1 JSON themes (Clean, System, Noto), on-demand SHA-256-verified local caching under application_cache()/fonts, /api/fonts/* + metab fonts CLI parity, and Playground Copy/Import/Save preset round-trip.
