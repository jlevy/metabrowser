---
type: is
id: is-01mb2ahwbxh5xfn31yhq94rxqq
title: Move PR and Issue page comment tally onto its own dark-font header line above commits/size
kind: task
status: closed
priority: 1
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-30T01:55:35.932Z
updated_at: 2026-12-30T03:18:49.988Z
started_at: 2026-12-30T01:56:10.074Z
closed_at: 2026-12-30T03:18:49.988Z
close_reason: "Merged in PR #1309"
resolution: null
duplicate_of: null
---
On the main PR page header, move the interactive '[💬 N comments]' tally off Tier 2 (.github-pull-meta after author/time) onto its own dedicated dark-font (.page-header-line, color: var(--text)) line directly above .github-pull-size ('30 commits · ...'), using consistent count-summary numeral typography. Apply matching placement on Issue page headers (below .github-pull-labels) for PR/Issue symmetry, and update header layout tests and docs.
