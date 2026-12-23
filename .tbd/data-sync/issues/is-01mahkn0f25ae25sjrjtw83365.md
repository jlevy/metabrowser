---
type: is
id: is-01mahkn0f25ae25sjrjtw83365
title: Wire event-log Details disclosure into shared mountOperationalStatus and Pulls refresh failures
kind: feature
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
review: null
created_at: 2026-12-23T14:07:30.273Z
updated_at: 2026-12-23T17:49:33.109Z
started_at: 2026-12-23T17:34:43.673Z
closed_at: 2026-12-23T17:49:33.109Z
close_reason: Implemented in Phase 1 Layer 2 (stack/err-p1-2-mandatory-details-and-surfaces)
resolution: null
duplicate_of: null
---
Gap 2 from the 2026-12-23 Pulls newer_cache investigation.

- docs/design-system-messages.md keeps diagnostic detail in the structured event log, and static/event-reports.js (showDetails / detailLines) already renders group.message (including newer_cache exact schema mismatch and cache-clear command) from /api/event-log/failures.
- Today pull-page.js is the only UI caller of mb.eventReports.showDetails. mountOperationalStatus (static/plugin-sdk-views.js) supports only a single button or external link and has no Details toggle or disclosure panel slot; pulls-panel.js#refreshFailure also discards last_refresh.at (needed to bound the since/until failure window).
- Extend OperationalStatus / mountOperationalStatus (with updated types.d.ts, styles.css, and shell.operational-status parity golden) to support an optional Details toggle wired to mb.eventReports.showDetails, and enable it for Pulls tab (pulls-panel.js), /pulls (pulls-page.js), and other mountOperationalStatus failures.

## Notes

Optionals removal scope: OperationalStatus discriminated union ("working" vs "paused"|"degraded"|"failed" requiring busy, retrying: boolean, action, non-null details: MetabrowserEventDetailsQuery); OperationalStatus["action"] discriminated union ({kind:"button", label, disabled} | {kind:"link", label, href} | null, removing href?:); MetabrowserEventDetailsQuery required fields ({client: string|null, since: string|null, until: string|null}) built by shared failureDetailsQuery(); MetabrowserEventDetails discriminated "off" variant requiring reason: string|null; unified RefreshFailureModel removing optional help?:/retrying?:/refreshing?:/failureHelp?: across pulls-panel.js, pull-files-tree.js, pull-page.js. Bump PLUGIN_SDK_VERSION across all built-in manifests and upgrade all callers (pulls-panel.js, pulls-page.js, source-ref-selector.js) in one commit.
