---
type: is
id: is-01m93nnbf7ps26305k0ej1h9ha
title: Inventory and remove ad hoc loading text across the app and built-in plugins
kind: task
status: in_progress
priority: 1
version: 14
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1106
    at: 2026-12-05T18:22:11.231Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555583059/job/145789941282
    at: 2026-12-05T19:04:05.574Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1106#pullrequestreview-6205296432
    at: 2026-12-05T19:04:05.576Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47563244919
    at: 2026-12-05T20:05:52.404Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1106#pullrequestreview-6205620092
    at: 2026-12-05T20:05:52.407Z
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
updated_at: 2026-12-06T17:55:06.537Z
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

Final review unit #1106 is ready for review at f02cd13321415ef396beb61674dd59e948f2375a. Hosted ci-ok passed on run 47555583059 and Astra found no remaining issues on this head. The local nav-metadata and stack-status integration tests passed on the private external-backed mount. The full local gate passed install and lint/parity before being stopped cleanly after hosted CI passed, with 1,928 unit cases passed.

The umbrella and the three follow-ups remain open. Files still includes the no-count footer, subtree retry placeholder, revision ages, and missing revisions (mb-cadx). Agents still includes the Home, Session and All Sessions loading paths and an additive typed count helper (mb-uvwt). The remaining comparison work is the changed-files tree, check catalog, and deferred/full diff loading geometry (mb-0m9r).

Progress-case documentation and shared-constructor ownership are in #1106 at 8fbdd8a4cbffd2ea3fee99b115cfe1417bb034c7. Astra Review E independently verified the amended diff and found no remaining issues. The 109 focused cases passed, including Agents Home Chrome and design/documentation checks. A negative probe showed the shared SDK call passes and direct spinner markup fails the single structural rule. Hosted CI 47563244919 and the local full gate are in progress. Files/revision, Agents Session/List, and deferred comparisons remain tracked under the existing child beads.

Hosted CI 47563244919 completed successfully at 8fbdd8a4cbffd2ea3fee99b115cfe1417bb034c7. Metabrowser returned ready for all eight guided-review steps and their references. The local full run was stopped after hosted CI passed. It reported an existing performance fixture sensitive to HFS+ coarse timestamps, which also passed in a fresh external-backed APFS test directory.

A second independent Astra audit confirmed that the three progress cases and lifecycle rules are documented, and that the working operational model consumes its description as accessible text while leaving visible messages to paused and failed states. The released index renderer still accepts arbitrary visible text. Child mb-olx4 under mb-uvwt now owns the typed count API and first-party call-site migration, without reopening the reported stack/chooser fixes or changing the public string call. The exact #1106 hosted job remains green; the full local APFS run is restarting after correcting the disposable clone to use the exact GitHub main base.

Exact #1106 full local run with correct base finished its parallel tier: 11623 passed, 14 skipped, 1 xfailed, two unchanged fixture failures (CI planner timeout and attached-checkout mock refresh network_error). Both selected on the exact revision passed serially in 10.83s. Full standard gate rerunning with two unit workers. Hosted exact-block green remains. Shell early-preview and empty first Pulls status are scoped under mb-onrf. Measured counts under mb-olx4 passed focused browserless goldens and independent Astra source review.
