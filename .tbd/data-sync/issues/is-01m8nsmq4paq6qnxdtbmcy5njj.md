---
type: is
id: is-01m8nsmq4paq6qnxdtbmcy5njj
title: Publish and verify Metabrowser CLI 0.15.0
kind: task
status: in_progress
priority: 1
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T08:38:07.162Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46413845573
    at: 2026-11-30T12:05:48.091Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/blob/32575b57390ddebaa082075b5107aa966fba7f55/CHANGELOG.md#0150
    at: 2026-11-30T12:05:48.422Z
delegate: codex@spud10
labels:
  - release
dependencies: []
parent_id: is-01m8nt2te92q9wrvsrsgf5gzw1
hold: blocked
hold_until: null
created_at: 2026-11-30T08:37:46.261Z
updated_at: 2026-11-30T12:05:49.737Z
started_at: 2026-11-30T08:38:06.768Z
---
After the stable release candidate and preparation PR pass the standard gates, record the approved exact SHA and complete notes. Publish through GitHub release and PyPI trusted publisher, verify tag and PyPI metadata, run isolated CLI and public Skill checks, and install the released CLI globally using uv.

## Notes

Release identity is 32575b57390ddebaa082075b5107aa966fba7f55 on main with green CI and passing locked audits, distribution and installed-wheel checks. Complete notes: https://github.com/jlevy/metabrowser/blob/32575b57390ddebaa082075b5107aa966fba7f55/CHANGELOG.md#0150. Notes SHA-256 22df6f3e0fdcc8b0172cb284b7685ff6c239d3c24b13d89cf17c01bdcceb0eba. The tag is available and PyPI 0.15.0 is absent. Publication awaits approval of this exact commit and complete notes plus explicit acceptance of the retained first-byte and interaction timings under docs/publishing.md. Hold beads mb-cy0p and mb-newf remain open.
