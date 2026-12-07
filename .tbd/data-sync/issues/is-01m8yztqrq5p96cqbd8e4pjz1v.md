---
type: is
id: is-01m8yztqrq5p96cqbd8e4pjz1v
title: Release Metabrowser CLI 0.17.0
kind: epic
status: in_progress
priority: 1
version: 18
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1057
    at: 2026-12-03T22:19:11.338Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47216071886
    at: 2026-12-03T22:27:31.251Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1068
    at: 2026-12-04T10:58:41.432Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1069
    at: 2026-12-04T10:58:41.436Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1070
    at: 2026-12-04T10:58:41.436Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1072
    at: 2026-12-04T10:58:41.436Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1075
    at: 2026-12-04T11:19:02.933Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1076
    at: 2026-12-04T11:29:21.913Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1077
    at: 2026-12-04T17:20:28.161Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1078
    at: 2026-12-04T17:36:32.080Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1079
    at: 2026-12-04T18:29:13.633Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1082
    at: 2026-12-04T18:57:26.297Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1083
    at: 2026-12-04T18:57:26.299Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1104
    at: 2026-12-07T00:01:08.928Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1105
    at: 2026-12-07T00:01:08.936Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1106
    at: 2026-12-07T00:01:08.936Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1107
    at: 2026-12-07T00:01:08.936Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1108
    at: 2026-12-07T00:01:08.936Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1109
    at: 2026-12-07T00:01:08.936Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1110
    at: 2026-12-07T00:01:08.936Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1111
    at: 2026-12-07T00:01:08.936Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1112
    at: 2026-12-07T00:01:08.936Z
delegate: codex@spud10
labels:
  - release
  - linear
  - Improvement
dependencies: []
child_order_hints:
  - is-01m8ywz3kvj56k7ksdgak8jvnn
  - is-01m8zaqghjd1tmedzcn8xcjsk9
hold: null
hold_until: null
created_at: 2026-12-03T22:19:04.842Z
updated_at: 2026-12-07T01:01:04.872Z
started_at: 2026-12-04T10:58:35.934Z
extensions:
  linear:
    id: d66f2a6c-c1af-469c-82b3-079fe1b0340d
    linked_at: 2026-12-03T22:20:05.807Z
---
Qualify the next compatible CLI minor against the published CLI 0.16.0, land the release notes and evidence, obtain exact-source approval, publish through trusted PyPI, and verify the installed commands and Agent Skill.

## Notes

Release-ready candidate commit: 5b91e8b21099016ddbc9a7ead130430d3d034bc5 (main CI 47719571599 GREEN across Python 3.12/3.13/3.14/3.14t). Performance hold (mb-ip18 / mb-3eqz) waived and closed by owner. changelog.d/ contains only README.md. Awaiting explicit owner approval of exact commit 5b91e8b21099016ddbc9a7ead130430d3d034bc5 and complete CHANGELOG.md 0.17.0 release notes to cut GitHub release v0.17.0 and publish to PyPI.
