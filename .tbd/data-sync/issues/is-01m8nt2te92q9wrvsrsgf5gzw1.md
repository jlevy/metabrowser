---
type: is
id: is-01m8nt2te92q9wrvsrsgf5gzw1
title: Release Metabrowser CLI 0.15.0
kind: epic
status: in_progress
priority: 1
version: 9
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T08:47:16.464Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/980
    at: 2026-11-30T08:47:16.465Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46413845573
    at: 2026-11-30T12:05:48.745Z
delegate: codex@spud10
labels:
  - linear
  - Improvement
  - release
dependencies: []
child_order_hints:
  - is-01m8men4j995t96p5m3f8n64y3
  - is-01m8nsmq4paq6qnxdtbmcy5njj
hold: null
hold_until: null
created_at: 2026-11-30T08:45:28.390Z
updated_at: 2026-11-30T12:05:50.062Z
started_at: 2026-11-30T08:46:45.795Z
extensions:
  linear:
    id: ccd267a9-26fc-48b4-a59a-335b418f4353
    linked_at: 2026-11-30T08:47:24.200Z
---
Stabilize the in-scope CLI and browser fixes, verify and review the exact installed-wheel candidate, publish 0.15.0 through the documented GitHub and PyPI flow, and verify the released CLI and public Skill.

## Notes

Stable fixes and release-preparation PR #972 landed. Exact release commit 32575b57390ddebaa082075b5107aa966fba7f55 has green main CI and passing locked audits, distribution and installed-wheel checks. Four exact-head Astra reviews and nine live guided review steps passed. Preparation beads closed. Publication bead mb-3jx3 is held for exact release approval and the two standard relative timing dispositions. The local native app runs the verified product candidate.
