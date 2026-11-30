---
type: is
id: is-01m8nsmq4paq6qnxdtbmcy5njj
title: Publish and verify Metabrowser CLI 0.15.0
kind: task
status: in_progress
priority: 1
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/972
    at: 2026-11-30T08:38:07.162Z
delegate: codex@spud10
labels:
  - release
dependencies: []
parent_id: is-01m8nt2te92q9wrvsrsgf5gzw1
hold: null
hold_until: null
created_at: 2026-11-30T08:37:46.261Z
updated_at: 2026-11-30T11:29:22.451Z
started_at: 2026-11-30T08:38:06.768Z
---
After the stable release candidate and preparation PR pass the standard gates, record the approved exact SHA and complete notes. Publish through GitHub release and PyPI trusted publisher, verify tag and PyPI metadata, run isolated CLI and public Skill checks, and install the released CLI globally using uv.

## Notes

The reviewed product passes installed-wheel hard responsiveness budgets and backend equivalence. The standard release pairs retain first-byte and interaction p95 threshold crossings, tracked in mb-cy0p and mb-newf. Corrected diagnostics show real timing variation with identical wheels and leave release attribution unresolved. Publication awaits the documented timing disposition plus approval of the exact landed SHA and complete notes. Preflight confirmed GitHub and PyPI 0.15.0 availability and the trusted publishing environment.
