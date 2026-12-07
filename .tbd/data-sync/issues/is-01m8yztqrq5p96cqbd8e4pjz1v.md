---
type: is
id: is-01m8yztqrq5p96cqbd8e4pjz1v
title: Release Metabrowser CLI 0.17.0
kind: epic
status: closed
priority: 1
version: 21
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
  - kind: other
    url: https://github.com/jlevy/metabrowser/releases/tag/v0.17.0
    at: 2026-12-07T03:48:43.938Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47739600999
    at: 2026-12-07T03:48:43.940Z
  - kind: other
    url: https://pypi.org/project/metabrowser/0.17.0/
    at: 2026-12-07T03:48:43.940Z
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
review: null
created_at: 2026-12-03T22:19:04.842Z
updated_at: 2026-12-07T03:48:46.316Z
started_at: 2026-12-04T10:58:35.934Z
closed_at: 2026-12-07T03:48:46.316Z
close_reason: CLI v0.17.0 published to PyPI from 4051335302e51b2aab087997c677a2b42a6e5a5c (run 47739600999) and passed all post-release PyPI, isolated CLI, and Agent Skill verification checks.
resolution: null
duplicate_of: null
extensions:
  linear:
    id: d66f2a6c-c1af-469c-82b3-079fe1b0340d
    linked_at: 2026-12-03T22:20:05.807Z
---
Qualify the next compatible CLI minor against the published CLI 0.16.0, land the release notes and evidence, obtain exact-source approval, publish through trusted PyPI, and verify the installed commands and Agent Skill.

## Notes

Published Metabrowser CLI v0.17.0 from approved RELEASE_COMMIT 4051335302e51b2aab087997c677a2b42a6e5a5c. GitHub release v0.17.0 created and tag verified. Publish to PyPI workflow 47739600999 passed in 44m4s. PyPI metadata verified: AGPL-3.0-or-later, Python 3.12-3.14, wheel SHA-256 c2a4cd13e55c9d8d0d41a967aa90527a543957b0e4d3d1171292b6dd2b5d2b6e, sdist SHA-256 fb5917708e990095d608bf994347a5adf7bdf6aae899c0d3d92c481e5cdddc23. Isolated uv tool run smoke tests passed (metabrowser 0.17.0, metab 0.17.0). Fresh Agent Skill install verified with skills@1.9.0 (published 2026-11-16T10:30:48Z) from git archive of 4051335302e51b2aab087997c677a2b42a6e5a5c: installed .claude/skills/metabrowser/SKILL.md byte-identical (cmp exit 0) and retains local-metab/uvx policy.
