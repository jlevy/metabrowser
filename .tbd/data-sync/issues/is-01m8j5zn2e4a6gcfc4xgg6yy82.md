---
type: is
id: is-01m8j5zn2e4a6gcfc4xgg6yy82
title: Revalidate named sources when WebKit restores a cached document
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hsk0z0medz8myn1ftjdyyx
created_at: 2026-11-28T22:56:29.773Z
updated_at: 2026-12-25T01:49:38.544Z
closed_at: 2026-11-29T05:44:03.366Z
close_reason: "Resolved in #941 through 68b86833. Astra verified the exact final head in review L, and Linux and macOS CI passed. The guided reviews and disposition replies are published."
resolution: null
duplicate_of: null
---
Restored browser documents must use ordinary foreground freshness to update a moving named tree source.
