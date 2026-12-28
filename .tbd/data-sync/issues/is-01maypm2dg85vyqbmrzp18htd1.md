---
type: is
id: is-01maypm2dg85vyqbmrzp18htd1
title: "Commits nav rows: show author avatar icon only (hide author name; keep full name on commit page)"
kind: task
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
created_at: 2026-12-28T16:09:32.847Z
updated_at: 2026-12-28T16:09:56.604Z
started_at: 2026-12-28T16:09:56.603Z
---
In the Commits tab in the nav column (showing all commits), display only the author's avatar/person icon (with accessible label / tooltip as appropriate, without cluttering the narrow nav row with the author name text), while keeping the full author name (and @login handle when resolved) on the commit page itself and commit hover summary. Check resolveCommitAuthor, actorIdentity, git-panel.js, styles.css, arch-interface-git-history.md, design-system.md, and all affected unit/session/Chrome tests.
