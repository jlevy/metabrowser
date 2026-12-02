---
type: is
id: is-01m8qpz55dg7wmd9d9528g1e2c
title: Box pull navigation refresh failures and truncated results
kind: bug
status: in_progress
priority: 3
version: 9
spec_path: docs/design-system.md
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
created_at: 2026-12-01T02:29:31.436Z
updated_at: 2026-12-02T22:40:24.464Z
started_at: 2026-12-01T02:29:56.855Z
---
The Pulls navigation already uses shared delayed spinners for the initial fetch and paging. Its plain count and age span also paints refresh failures and truncated-results warnings. Use the compact notice and remedy affordance appropriate to the navigation pane for those two conditions. Keep counts, freshness, passive connection metadata, and background refresh feedback in their existing locations. Confirm behavior and reflow at a narrow width.

## Notes

The combined local release rehearsal at 1e210aa78e7bcd8647ecf33f8149fdd8033ca96f contains all three reviewed notice fixes, the test-only rendered typography fix, and the existing CLI/native release candidates. All five affected UI goldens, 19 commands, four focused Chrome scenarios, and the app contract check passed. This is isolated rehearsal evidence, separate from the exact branch gates.

Immediate Pulls operational-status and typed-log fix is published separately as draft PR https://github.com/jlevy/metabrowser/pull/1022 for child mb-fos2. Head 64d7becec7321517dc802c7bd483e50675d1c9bc has 413 focused tests and both UI goldens (10 commands) passing; startup is 14 bytes under budget. Hosted CI run 46986669603 and independent review remain required. Keep it draft; #1017 has merge priority. Broader current-surface consistency remains tracked by mb-71qm.
