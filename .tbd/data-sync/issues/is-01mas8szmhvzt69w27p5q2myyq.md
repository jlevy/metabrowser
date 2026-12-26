---
type: is
id: is-01mas8szmhvzt69w27p5q2myyq
title: Enforce .chrome-prose sans typography on issue comments/descriptions, Pulse release notes, and every KPress host
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-26T13:31:54.385Z
updated_at: 2026-12-26T14:04:26.483Z
started_at: 2026-12-26T13:32:02.596Z
closed_at: 2026-12-26T14:04:26.483Z
close_reason: "Merged to main in PR #1250 (review A addressed in dbfce3d6e, CI 51957743497 passed)"
resolution: null
duplicate_of: null
---
Issue descriptions and comments (issue-page.js:makeTextSlot) and Overview/Pulse GitHub release notes (pulse-view.js) mount inert KPress Markdown without .chrome-prose, so they render in serif (with italic KPress h2s) whenever the serif reading-font flag (data-prose-font=serif) is enabled. test_serif_is_only_for_documents missed both because it only checked files already containing 'chrome-prose' rather than classifying every KPress/md-body host in src/metabrowser/.
