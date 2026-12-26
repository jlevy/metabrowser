---
type: is
id: is-01mas8szmhvzt69w27p5q2myyq
title: Enforce .chrome-prose sans typography on issue comments/descriptions, Pulse release notes, and every KPress host
kind: bug
status: in_progress
priority: 1
version: 2
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-26T13:31:54.385Z
updated_at: 2026-12-26T13:32:02.599Z
started_at: 2026-12-26T13:32:02.596Z
---
Issue descriptions and comments (issue-page.js:makeTextSlot) and Overview/Pulse GitHub release notes (pulse-view.js) mount inert KPress Markdown without .chrome-prose, so they render in serif (with italic KPress h2s) whenever the serif reading-font flag (data-prose-font=serif) is enabled. test_serif_is_only_for_documents missed both because it only checked files already containing 'chrome-prose' rather than classifying every KPress/md-body host in src/metabrowser/.
