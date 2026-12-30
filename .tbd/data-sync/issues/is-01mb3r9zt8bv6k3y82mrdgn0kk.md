---
type: is
id: is-01mb3r9zt8bv6k3y82mrdgn0kk
title: Add 'Show merges' checkbox (default off) with physics-spaced compact merge rows in Commits tab
kind: feature
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-30T15:15:11.813Z
updated_at: 2026-12-30T15:15:25.783Z
started_at: 2026-12-30T15:15:25.780Z
---
Add a 'Show merges' checkbox (default off) in the Commits tab toolbar (#nav-toolbar-git, with tally in #nav-metadata-git matching Files/Pulls/Issues). When off, omit merge commit messages and compact merge rows using a physics-based spring height model (10px single, tightening smoothly to 6px for consecutive merge runs while preserving natural breathing gaps to adjacent commits, keeping ref-bearing merges legible, and keeping hover tooltips and click selection intact). Checking 'Show merges' restores full 22px merge rows.
