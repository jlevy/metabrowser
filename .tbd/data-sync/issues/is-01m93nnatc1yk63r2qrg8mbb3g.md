---
type: is
id: is-01m93nnatc1yk63r2qrg8mbb3g
title: Migrate stack comparison and branch chooser loading to shared progress indicators
kind: bug
status: closed
priority: 1
version: 4
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1106
    at: 2026-12-05T18:22:10.697Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
review: null
created_at: 2026-12-05T17:57:34.154Z
updated_at: 2026-12-05T19:04:07.487Z
started_at: 2026-12-05T17:59:15.594Z
closed_at: 2026-12-05T19:04:07.487Z
close_reason: "Shared progress construction and reported stack/chooser cases are implemented at f02cd1332. Exact-head Astra review and hosted ci-ok passed. PR is ready: https://github.com/jlevy/metabrowser/pull/1106"
resolution: null
duplicate_of: null
---
Replace visible stack Fetching/Waiting PR-number lists and branch chooser Fetching/Loading text with the appropriate existing shared progress presentation. Initial comparison/content absent uses case 2, retained content getting updates uses case 3, and quick waits remain quiet. Keep meaningful accessibility, exact pending/ref/stack semantics, warnings, and actionable failures. Include the named regressions in the shared progress PR.
