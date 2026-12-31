---
type: is
id: is-01mb6cneq8a5pan6nqe1wzaqke
title: Correct the 0.20.0 Code tab description and stale native release checklist
kind: task
status: open
priority: 1
version: 1
spec_path: TODO.md
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
created_at: 2026-12-31T15:49:27.909Z
updated_at: 2026-12-31T15:49:27.909Z
---
v0.20.0 (0293639f5) describes Complexity Terrain, Bow-Tie Dependency Well and Karyotype in CHANGELOG.md lines 27–34. Those panels were removed before release in #1339. The final tag has a report-only Code tab and no matching modules. Use the shipped wording for public release notes and correct the changelog in the release workflow without moving the tag. Suggested wording — The Code tab shows measured code, comment and blank lines, coverage by language, and folders ranked by code lines. Use Show ignored to include ignored files. The tab stays hidden when fdu is missing or older than 0.8.0. Keep the independent availability and CLI route details. The macOS preparation checklist in docs/dev-publishing.md still says to clear the native fragment queue, retired by #1247. Remove that instruction when refreshing the release docs. Release is owned separately.
