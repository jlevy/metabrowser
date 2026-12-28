---
type: is
id: is-01maypm2dg85vyqbmrzp18htd1
title: "Commits nav rows: show author avatar icon only (hide author name; keep full name on commit page)"
kind: task
status: closed
priority: 2
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
review: null
created_at: 2026-12-28T16:09:32.847Z
updated_at: 2026-12-28T18:11:25.204Z
started_at: 2026-12-28T16:09:56.603Z
closed_at: 2026-12-28T18:11:25.204Z
close_reason: "Landed in cosmetic_code_fixes (35912429c): added iconOnly option to actorIdentity/actorIdentityHtml, switched Commits nav rows (.git-graph-row) to icon-only author avatars while preserving full author names on the commit page and hover summary, updated design-system/architecture/SDK docs, goldens, and Chrome tests."
resolution: null
duplicate_of: null
---
In the Commits tab in the nav column (showing all commits), display only the author's avatar/person icon (with accessible label / tooltip as appropriate, without cluttering the narrow nav row with the author name text), while keeping the full author name (and @login handle when resolved) on the commit page itself and commit hover summary. Check resolveCommitAuthor, actorIdentity, git-panel.js, styles.css, arch-interface-git-history.md, design-system.md, and all affected unit/session/Chrome tests.
