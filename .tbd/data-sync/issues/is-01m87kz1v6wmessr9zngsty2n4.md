---
type: is
id: is-01m87kz1v6wmessr9zngsty2n4
title: "Guided review: an out-of-date guide is a one-line warning with a remedy, and keeps working"
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/795
    at: 2026-11-24T21:25:18.891Z
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
created_at: 2026-11-24T20:29:11.396Z
updated_at: 2026-12-23T14:18:04.185Z
started_at: 2026-11-24T20:38:44.176Z
closed_at: 2026-11-24T22:13:05.907Z
close_reason: "Fixed in #795"
resolution: null
duplicate_of: null
---
guided-review.js (around :360) renders the stale notice with commit lists, SHAs, merge-base and rebase talk, and changed file paths. Replace with one warning line and one remedy (the author re-pins the guide), keep showing the steps, and mark only the affected steps subtly. Keep the details in the guided-review route's JSON. Update the session, mount checks, goldens, and docs.
