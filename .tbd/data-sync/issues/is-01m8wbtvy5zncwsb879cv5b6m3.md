---
type: is
id: is-01m8wbtvy5zncwsb879cv5b6m3
title: Report Pulls refresh failures through shared operational status and logs
kind: bug
status: closed
priority: 2
version: 6
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1022
    at: 2026-12-02T23:23:03.721Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8qpz55dg7wmd9d9528g1e2c
hold: null
hold_until: null
review: null
created_at: 2026-12-02T21:51:08.741Z
updated_at: 2026-12-02T23:57:10.791Z
started_at: 2026-12-02T21:53:10.434Z
closed_at: 2026-12-02T23:57:10.790Z
close_reason: null
resolution: null
duplicate_of: null
---
Distinguish temporary pull-list refresh failures from advisories about the document or pull request. Keep the last usable list, map typed failure causes to concise copy and an available remedy in shared navigation status, and record bounded structured diagnostics in the existing operational event log. Check the live kpress failure and pin the visible state, reset behavior, and emitted event in existing CLI and browserless goldens.

## Notes

Draft PR: https://github.com/jlevy/metabrowser/pull/1022

Published head 64d7becec7321517dc802c7bd483e50675d1c9bc includes the focused fix f8d4146be and clean integration of main 7f8652646. The shared lazy navigation footer keeps cached rows usable, preserves Retry focus, and separates content advisories. Backend refresh completion and browser-only request failures use the existing correlated JSONL event log.

Fresh focused suite: 413 passed. Both UI goldens: 10 commands passed. Startup: 225,777 bytes, 14 bytes under budget. The unchanged UI source also passed the narrow/wide light/dark Chrome regression. Hosted CI run 46986669603 and independent review remain required; keep draft and leave merge priority to #1017.

Final publication: https://github.com/jlevy/metabrowser/pull/1022 is ready for review at eaf5cb956674ff3311a444fbf7dd5277486b4e7e. Hosted CI completed successfully, including ci-ok: https://github.com/jlevy/metabrowser/actions/runs/46992231579. Both confirmed review findings are addressed; the tab round trip and unchanged HTTP 304 restore the current scoped operation, and disposal cannot revive it. All six guide steps and 17 references were ready at this head; CI wording was updated after completion. Final local construction checks: 153 tests, three UI goldens (12 commands), and full lint passed. The production fix also passed 35 focused tests and the Chrome footer regression. Local combination 81b1867a with main through #1017 passed 199 targeted tests, three JavaScript type gates, and startup at 51 bytes under budget; that merge remains unpublished. Exact newest-main 2c75096c5555ee0f910c902dd1a9f754b8820177 plus eaf5 merge-tree is clean (ae587884d5a68f48b12113a4121f724d4842d17e). No PR merge was performed; the coordinator is waiting for newest main verification.
