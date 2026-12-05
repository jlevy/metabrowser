---
type: is
id: is-01m93pjaej99a0awr53nnr0kyv
title: Unify comparison, structured rows, and diagnostics progress
kind: task
status: open
priority: 1
version: 1
spec_path: docs/design-system.md
labels: []
dependencies: []
parent_id: is-01m93nnbf7ps26305k0ej1h9ha
created_at: 2026-12-05T18:13:24.049Z
updated_at: 2026-12-05T18:13:24.049Z
---
Migrate visible Listing changed files in github/pull-files-view.js and any genuinely visible pending checks in pull-page.js. Keep filesUnavailable's case 2 changes label where it is already accessible only. Use shared delayed marks for structured-node-table.js and diff-view.js while preserving their accessible names, one owner, retention and paging behavior. Replace standalone Reading the event log text in the shared event-reports and pull-page Details panels and review the event-log Load More button. Preserve real diagnostic thresholds, counts, and remedies. Existing content labels may still show freshness feedback.
