---
type: is
id: is-01m8nt2te92q9wrvsrsgf5gzw1
title: Release Metabrowser CLI 0.15.0
kind: epic
status: closed
priority: 1
version: 13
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
  - kind: other
    url: https://github.com/jlevy/metabrowser/releases/tag/v0.15.0
    at: 2026-11-30T18:02:00.351Z
  - kind: other
    url: https://pypi.org/project/metabrowser/0.15.0/
    at: 2026-11-30T18:02:00.955Z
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
review: null
created_at: 2026-11-30T08:45:28.390Z
updated_at: 2026-12-02T00:44:07.675Z
started_at: 2026-11-30T08:46:45.795Z
closed_at: 2026-12-02T00:44:07.674Z
close_reason: Metabrowser CLI 0.15.0 is published and verified on GitHub and PyPI. Both preparation and publication beads are closed. The separately tracked performance investigations remain open.
resolution: null
duplicate_of: null
extensions:
  linear:
    id: ccd267a9-26fc-48b4-a59a-335b418f4353
    linked_at: 2026-11-30T08:47:24.200Z
---
Stabilize the in-scope CLI and browser fixes, verify and review the exact installed-wheel candidate, publish 0.15.0 through the documented GitHub and PyPI flow, and verify the released CLI and public Skill.

## Notes

Metabrowser CLI 0.15.0 is published on GitHub and PyPI at 32575b57390ddebaa082075b5107aa966fba7f55. The tagged gate, external installs, registry files, local uv tool, and native app runtime passed verification. Publish bead mb-3jx3 is closed. The relative timings were accepted for this release and their cause-investigation beads remain open.
