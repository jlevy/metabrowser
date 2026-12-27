---
type: is
id: is-01marfj967da4p1wz8r8f8m062
title: test_pulse_chrome fails instead of skipping where Git is below the floor
kind: bug
status: open
priority: 4
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T06:10:47.623Z
updated_at: 2026-12-27T15:41:44.352Z
---
2026-12-26: test_pulse_tab_bands_releases_refs_themes_and_isolation_in_chrome reads /api/source/refs?kind=tag, which answers 409 unsupported_git under Git older than the repository's floor. Its five sibling chrome tests skip for that reason; this one has no such guard, so it fails there. CI's Git is new enough and runs it.
