---
type: is
id: is-01m8hmakgyx3k77mn13v0yj6ek
title: Prepare CLI v0.14.0 ahead of the first native app release
kind: task
status: in_progress
priority: 1
version: 30
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/937
    at: 2026-11-28T19:24:01.166Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/928
    at: 2026-11-28T22:23:15.301Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/929
    at: 2026-11-28T22:23:15.302Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/938
    at: 2026-11-28T22:23:15.302Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/943
    at: 2026-11-28T22:44:06.949Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/950
    at: 2026-11-28T23:09:48.926Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/951
    at: 2026-11-29T00:00:52.323Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46204214407
    at: 2026-11-29T00:00:52.325Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/952
    at: 2026-11-29T00:16:38.403Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/953
    at: 2026-11-29T00:47:58.896Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46210553626
    at: 2026-11-29T01:28:32.453Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/954
    at: 2026-11-29T01:58:13.338Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46211817784
    at: 2026-11-29T01:58:13.339Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46213989823
    at: 2026-11-29T02:04:51.125Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/954#pullrequestreview-6101007092
    at: 2026-11-29T02:04:51.126Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46214082031
    at: 2026-11-29T02:09:11.109Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46214082031/job/141194058517
    at: 2026-11-29T02:41:01.857Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/955
    at: 2026-11-29T02:44:37.119Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46217416731
    at: 2026-11-29T02:52:59.868Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/releases/tag/v0.14.0
    at: 2026-11-29T03:22:16.795Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46219989298
    at: 2026-11-29T03:22:16.796Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46217783777
    at: 2026-11-29T03:22:16.796Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m7hhr43k5rc7ytbxg1vx031s
parent_id: is-01m7hgpc9550w78kmwqsvv64xh
child_order_hints:
  - is-01m8j4rxpkhdry2rfa5tes5ywj
  - is-01m8j50mbb7dmq39wya2g918yc
  - is-01m8j9kg0gdrkprqfxzqvx9wpa
  - is-01m8jbndxrbwjr6bmbyd3h3pdr
  - is-01m8jggen93tp83dg7czsmf1g7
  - is-01m8jk3wwkpssf5hzt14qa1k6k
  - is-01m8jm8nvty192b31wzms6fwv7
hold: null
hold_until: null
created_at: 2026-11-28T17:47:54.269Z
updated_at: 2026-11-29T03:22:16.796Z
started_at: 2026-11-28T17:58:59.663Z
---
Readiness survey at main f40a784913cd52e4244558f6ae109e4d4f11192d. Prepare the CLI changelog and exact release candidate, run the published v0.13.0 performance comparison, and verify the candidate against the complete release gate. Prioritize bounded legacy structured parsing (mb-7th1) and a Markdown worker memory ceiling (mb-zrng) before proposing a tag. Review the recurring CI timing headroom under mb-j5j2 and the owner-host watcher issue under mb-4bu6. Coordinate the native app runtime minimum and published flag with mb-1d8p. Publication follows review of the exact candidate commit and notes.

## Notes

Latest reviewed stack merged and main CI/macOS CI passed. Before tagging: resolve or explicitly triage mb-7th1 and mb-zrng, run make verify, benchmark against published 0.13.0, assemble release notes, and verify the published wheel in isolation. The native app follows after the CLI is published, using the coordinated 0.14.0 minimum.

Release prep #954 is reviewed, with its guided review and eight file references verified on 47fbd95262722ac969ddede053fb6264adba3973. The shipping source tree and packaging inputs match full-verify and benchmark source 62340bb757119ca3dbcd98cba552dc4aa174f7c9. The explicit 0.14.0 interaction-p95 disposition is in experiment 129 and the remaining work stays open under mb-5w2j. Draft public notes exact SHA-256: 4f5b52495922d1eed266627c457b94a897a07b6f85ce648052b8fcf562e4830e. Still waiting for exact prep and then post-merge CI and publication.

Release-prep PR #954 merged as 2ae7a60208fc2551357618fcb42675b8f52a7059. The merge has the exact verified PR source tree and matches the measured runtime. Waiting for post-merge CI and full verify 46214082031 before tagging.

The test-only fix #955 merged at b0c894fe71f927827b0a30ea9f366e3ad04f24d3 after independent review, focused Chrome runs, and normal CI. This is the publication source if its exact full gate and post-merge CI pass. Shipping source and lock inputs still match measured runtime 62340bb7. Full verify run 46217416731 checks exact candidate source d4de5483.
RELEASE_COMMIT=b0c894fe71f927827b0a30ea9f366e3ad04f24d3
RELEASE_NOTES_SHA256=4f5b52495922d1eed266627c457b94a897a07b6f85ce648052b8fcf562e4830e
POST_MERGE_CI=46217783777
VERIFY_RUN=46217416731

Published the GitHub release v0.14.0 at the exact commit above. Trusted PyPI publication run 46219989298 is in progress. Public artifact smoke, global uv update, native app restart, and browser demonstration are pending.
