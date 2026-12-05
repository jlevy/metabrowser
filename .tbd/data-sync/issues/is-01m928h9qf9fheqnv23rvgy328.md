---
type: is
id: is-01m928h9qf9fheqnv23rvgy328
title: Do not keep Chrome capture alive after the shutdown deadline
kind: bug
status: closed
priority: 1
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1101#pullrequestreview-6200550331
    at: 2026-12-05T04:56:00.956Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1101#pullrequestreview-6200624522
    at: 2026-12-05T04:56:00.957Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47480592531
    at: 2026-12-05T04:56:00.957Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91v1expg8g395y8b8x9nx2r
hold: null
hold_until: null
review: null
created_at: 2026-12-05T04:48:56.046Z
updated_at: 2026-12-05T05:41:28.538Z
started_at: 2026-12-05T04:50:37.907Z
closed_at: 2026-12-05T05:41:28.537Z
close_reason: "Merged #1101 at 64f7afb8 after independent follow-up confirmed the real-child lifetime regression. The exact revision completed 14 of 14 hosted captures."
resolution: null
duplicate_of: null
---
Review A1 on #1101 found that destroying stderr leaves a live ChildProcess handle referenced after both bounded waits. Unreference only an unconfirmed child after preserving the error and owned profile. Prove normal driver exit while the exact test helper is still alive.
