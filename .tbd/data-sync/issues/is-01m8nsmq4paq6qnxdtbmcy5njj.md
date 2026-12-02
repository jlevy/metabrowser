---
type: is
id: is-01m8nsmq4paq6qnxdtbmcy5njj
title: Publish and verify Metabrowser CLI 0.15.0
kind: task
status: closed
priority: 1
version: 14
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
  - kind: other
    url: https://pypi.org/project/metabrowser/0.15.0/
    at: 2026-11-30T18:01:59.949Z
delegate: codex@spud10
labels:
  - release
dependencies: []
parent_id: is-01m8nt2te92q9wrvsrsgf5gzw1
hold: null
hold_until: null
created_at: 2026-11-30T08:37:46.261Z
updated_at: 2026-11-30T18:02:01.716Z
started_at: 2026-11-30T08:38:06.768Z
closed_at: 2026-11-30T18:02:01.715Z
close_reason: Published and verified GitHub and PyPI 0.15.0, verified the registry artifacts and Skill, upgraded the global uv CLI, and restarted and checked the local app on the released runtime.
resolution: null
duplicate_of: null
---
After the stable release candidate and preparation PR pass the standard gates, record the approved exact SHA and complete notes. Publish through GitHub release and PyPI trusted publisher, verify tag and PyPI metadata, run isolated CLI and public Skill checks, and install the released CLI globally using uv.

## Notes

Released 0.15.0 from 32575b57390ddebaa082075b5107aa966fba7f55. The GitHub tag, exact notes, and trusted PyPI workflow passed verification. Downloaded wheel and source archive matched registry hashes, and 693 runtime files matched the verified pre-release wheel. All three isolated CLI calls, doctor, and a fresh public Skill install passed. The global uv tool now runs CLI 0.15.0 on Python 3.14.7 with YAML acceleration. The local macOS app was restarted on that same tool and four loopback servers served the verified UI asset.
