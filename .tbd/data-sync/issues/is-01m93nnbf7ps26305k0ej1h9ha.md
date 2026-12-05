---
type: is
id: is-01m93nnbf7ps26305k0ej1h9ha
title: Inventory and remove ad hoc loading text across the app and built-in plugins
kind: task
status: in_progress
priority: 1
version: 7
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1106
    at: 2026-12-05T18:22:11.231Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
child_order_hints:
  - is-01m93pj93vcgq2fyhr2k48afr4
  - is-01m93pj9qqcwkrn3x003466cy0
  - is-01m93pjaej99a0awr53nnr0kyv
hold: null
hold_until: null
created_at: 2026-12-05T17:57:34.820Z
updated_at: 2026-12-05T18:22:11.232Z
started_at: 2026-12-05T17:59:15.611Z
---
Catalog actual pending code paths across core and built-in plugins with source locations, existing component, required case 1/2/3, and migration/PR tracking. Migrate scoped exceptions to shared construction; distinguish visible standalone prose from screen-reader status, rendered content, retained scan counts and meaningful terminal messages. Use existing file crawl and initial breathing blocks as reference. Review the complete inventory and remaining paths before closing.

## Notes

PR #1106 migrates the stack page Fetching/Waiting notices, revision list and origin, Pulls cold read and scrolling, pull header's initial note, Markdown transclusions, initial SQLite/FSQlite views, SoftSchema index, folder distribution no-count status, structured Values continuation, shared event Details, and standalone event timeline. A confirmed operation or delayed missing slot owns one mark; settled and failed reads clear it. Retain scan counts, usable rows, widget actions, and accessible labels.

Already appropriate: the Files scan is the measured case 3 reference, folder distribution's pending summary has an accessible-only label, Git history and recent-file initial placeholders are case 2, GitHub changesPending's Fetching changes is an accessible-only label, and old timestamps or a legitimate diagnostic threshold are factual status/freshness rather than a generic pending message. Keep the file and Git selection handoff quiet.

Open follow-ups:
- mb-cadx: app.js's visible Still scanning subtree, fallback Files scan text when no count is known, regrouping and file ages, and missing-commit status in source-freshness.js. Coordinate changes in the eagerly shipped shell with the startup byte budget.
- mb-uvwt: SQLite/FSQlite, SoftSchema and folder distribution migrate in #1106. Agents home, its progress model and session view still need current catalog and live-session panes moved onto the same path. Preserve counts and scope changes outside the real-time meter. Narrow the public legacy renderIndexProgress message seam with an additive measured-count wrapper when updating this family.
- mb-0m9r: structured Values and event-log Details move in #1106. Remaining visible candidate: the line Listing changed files in github/pull-files-view.js, and checks readiness notes where they indicate activity only. Compare each diff-view progressBox call with the two shared delayed shapes before replacing its already-accessible-only label or changing current rendered layout.
