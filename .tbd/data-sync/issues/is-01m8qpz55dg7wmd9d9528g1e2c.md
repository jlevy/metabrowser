---
type: is
id: is-01m8qpz55dg7wmd9d9528g1e2c
title: Box pull navigation refresh failures and truncated results
kind: bug
status: closed
priority: 3
version: 12
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1022
    at: 2026-12-02T23:23:06.701Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01m8wbtvy5zncwsb879cv5b6m3
  - is-01m8wbtwe074d9p3rymtpnmd6j
  - is-01m8wct2c0n1qsgrmt0e7qkr2p
  - is-01m8wd8rer58r07sek8wagf6wz
hold: null
hold_until: null
review: null
created_at: 2026-12-01T02:29:31.436Z
updated_at: 2026-12-02T23:57:10.805Z
started_at: 2026-12-01T02:29:56.855Z
closed_at: 2026-12-02T23:57:10.805Z
close_reason: null
resolution: null
duplicate_of: null
---
The Pulls navigation already uses shared delayed spinners for the initial fetch and paging. Its plain count and age span also paints refresh failures and truncated-results warnings. Use the compact notice and remedy affordance appropriate to the navigation pane for those two conditions. Keep counts, freshness, passive connection metadata, and background refresh feedback in their existing locations. Confirm behavior and reflow at a narrow width.

## Notes

The combined local release rehearsal at 1e210aa78e7bcd8647ecf33f8149fdd8033ca96f contains all three reviewed notice fixes, the test-only rendered typography fix, and the existing CLI/native release candidates. All five affected UI goldens, 19 commands, four focused Chrome scenarios, and the app contract check passed. This is isolated rehearsal evidence, separate from the exact branch gates.

Immediate Pulls operational-status and typed-log fix is published separately as draft PR https://github.com/jlevy/metabrowser/pull/1022 for child mb-fos2. Head 64d7becec7321517dc802c7bd483e50675d1c9bc has 413 focused tests and both UI goldens (10 commands) passing; startup is 14 bytes under budget. Hosted CI run 46986669603 and independent review remain required. Keep it draft; #1017 has merge priority. Broader current-surface consistency remains tracked by mb-71qm.

Final publication: https://github.com/jlevy/metabrowser/pull/1022 is ready for review at eaf5cb956674ff3311a444fbf7dd5277486b4e7e. Hosted CI completed successfully, including ci-ok: https://github.com/jlevy/metabrowser/actions/runs/46992231579. Both confirmed review findings are addressed; the tab round trip and unchanged HTTP 304 restore the current scoped operation, and disposal cannot revive it. All six guide steps and 17 references were ready at this head; CI wording was updated after completion. Final local construction checks: 153 tests, three UI goldens (12 commands), and full lint passed. The production fix also passed 35 focused tests and the Chrome footer regression. Local combination 81b1867a with main through #1017 passed 199 targeted tests, three JavaScript type gates, and startup at 51 bytes under budget; that merge remains unpublished. Exact newest-main 2c75096c5555ee0f910c902dd1a9f754b8820177 plus eaf5 merge-tree is clean (ae587884d5a68f48b12113a4121f724d4842d17e). No PR merge was performed; the coordinator is waiting for newest main verification.
