---
type: is
id: is-01mahkn0f25ae25sjrjtw83365
title: Wire event-log Details disclosure into shared mountOperationalStatus and Pulls refresh failures
kind: feature
status: open
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
created_at: 2026-12-23T14:07:30.273Z
updated_at: 2026-12-23T14:18:05.112Z
---
Gap 2 from the 2026-12-23 Pulls newer_cache investigation.

- docs/design-system-messages.md keeps diagnostic detail in the structured event log, and static/event-reports.js (showDetails / detailLines) already renders group.message (including newer_cache exact schema mismatch and cache-clear command) from /api/event-log/failures.
- Today pull-page.js is the only UI caller of mb.eventReports.showDetails. mountOperationalStatus (static/plugin-sdk-views.js) supports only a single button or external link and has no Details toggle or disclosure panel slot; pulls-panel.js#refreshFailure also discards last_refresh.at (needed to bound the since/until failure window).
- Extend OperationalStatus / mountOperationalStatus (with updated types.d.ts, styles.css, and shell.operational-status parity golden) to support an optional Details toggle wired to mb.eventReports.showDetails, and enable it for Pulls tab (pulls-panel.js), /pulls (pulls-page.js), and other mountOperationalStatus failures.
