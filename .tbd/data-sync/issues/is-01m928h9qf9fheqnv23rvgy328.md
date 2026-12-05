---
type: is
id: is-01m928h9qf9fheqnv23rvgy328
title: Do not keep Chrome capture alive after the shutdown deadline
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91v1expg8g395y8b8x9nx2r
hold: null
hold_until: null
created_at: 2026-12-05T04:48:56.046Z
updated_at: 2026-12-05T04:50:37.908Z
started_at: 2026-12-05T04:50:37.907Z
---
Review A1 on #1101 found that destroying stderr leaves a live ChildProcess handle referenced after both bounded waits. Unreference only an unconfirmed child after preserving the error and owned profile. Prove normal driver exit while the exact test helper is still alive.
