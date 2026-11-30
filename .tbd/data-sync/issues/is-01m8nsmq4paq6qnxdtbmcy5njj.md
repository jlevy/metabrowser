---
type: is
id: is-01m8nsmq4paq6qnxdtbmcy5njj
title: Publish and verify Metabrowser CLI 0.15.0
kind: task
status: in_progress
priority: 1
version: 11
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
  - kind: other
    url: https://github.com/jlevy/metabrowser/releases/tag/v0.15.0
    at: 2026-11-30T17:23:47.403Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46472439463
    at: 2026-11-30T17:23:47.797Z
delegate: codex@spud10
labels:
  - release
dependencies: []
parent_id: is-01m8nt2te92q9wrvsrsgf5gzw1
hold: null
hold_until: null
created_at: 2026-11-30T08:37:46.261Z
updated_at: 2026-11-30T17:23:48.169Z
started_at: 2026-11-30T08:38:06.768Z
---
After the stable release candidate and preparation PR pass the standard gates, record the approved exact SHA and complete notes. Publish through GitHub release and PyPI trusted publisher, verify tag and PyPI metadata, run isolated CLI and public Skill checks, and install the released CLI globally using uv.

## Notes

User approved publication of the exact release commit 32575b57390ddebaa082075b5107aa966fba7f55 and complete notes, accepting the two documented relative timing results for publication. Created GitHub release v0.15.0 and verified the remote tag and release body. The trusted publish workflow is running. A fresh Skill install from the released Git commit already passed. Continue through PyPI artifact checks, isolated CLI smoke tests, installed CLI upgrade, and local app restart.
