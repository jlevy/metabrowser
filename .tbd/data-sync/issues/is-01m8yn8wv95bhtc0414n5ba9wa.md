---
type: is
id: is-01m8yn8wv95bhtc0414n5ba9wa
title: Split the admitted-Git acceptance tier on main before it reaches its job time limit
kind: bug
status: in_progress
priority: 1
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1054
    at: 2026-12-03T19:23:10.870Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1055
    at: 2026-12-03T20:08:38.185Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1056
    at: 2026-12-03T20:33:40.223Z
delegate: codex@spud10
labels: []
dependencies: []
child_order_hints:
  - is-01m8yq6jwx4dbr5bpc92xyj3n5
hold: null
hold_until: null
created_at: 2026-12-03T19:14:34.470Z
updated_at: 2026-12-03T20:33:40.224Z
started_at: 2026-12-03T19:15:17.792Z
---
Main CI run 47178249166 at 86c7a8b8c cancelled Git 2.43.7 at 94% when the eight-minute job limit elapsed. Git, Python, and npm caches were restored; no assertion had failed. Prior main run 47174908326 passed this release in 5:52 and Git 2.50.1 in 6:59. The standard short PR path already partitions the same acceptance tier by whole file into two shards. Run both shards for each admitted Git on main and red-main PRs, preserving versions, gates, content and the existing deadline. Record actual wall times after the full rescue run.
