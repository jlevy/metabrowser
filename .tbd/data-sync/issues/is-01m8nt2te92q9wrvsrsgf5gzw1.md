---
type: is
id: is-01m8nt2te92q9wrvsrsgf5gzw1
title: Release Metabrowser CLI 0.15.0
kind: epic
status: in_progress
priority: 1
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T08:47:16.464Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/980
    at: 2026-11-30T08:47:16.465Z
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
updated_at: 2026-11-30T11:29:22.773Z
started_at: 2026-11-30T08:46:45.795Z
extensions:
  linear:
    id: ccd267a9-26fc-48b4-a59a-335b418f4353
    linked_at: 2026-11-30T08:47:24.200Z
---
Stabilize the in-scope CLI and browser fixes, verify and review the exact installed-wheel candidate, publish 0.15.0 through the documented GitHub and PyPI flow, and verify the released CLI and public Skill.

## Notes

Stable product fixes are merged and the local native app was restarted on their verified installed wheel. PR #972 carries the 0.15.0 notes, exact performance comparisons, diagnostic evidence, and the rehearsed isolated Skill install check. The independent reviews of the final prep head passed. Publication still depends on the standard timing and exact release approval gates.
