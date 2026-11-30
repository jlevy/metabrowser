---
type: is
id: is-01m8mtkcxqvbdgk0sx0r1cf70t
title: Check regular key paint and highlighted values in fenced Source
kind: bug
status: closed
priority: 2
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8mq2vcfzvkagknfahh27qps
hold: null
hold_until: null
created_at: 2026-11-29T23:35:17.173Z
updated_at: 2026-11-29T23:38:57.877Z
started_at: 2026-11-29T23:36:02.892Z
closed_at: 2026-11-29T23:38:57.874Z
close_reason: "Fixed in 4703df5a8. Both live Chrome tests passed at the exact head, and the three-way check with #969 retained the tab navigation and key/value predicate."
resolution: null
duplicate_of: null
---
PR #967 exact-head CI run 46323248431, Chrome shard 5/6. The shared table acceptance check expected YAML and JSON keys to differ from the surrounding code color. Require semantic key/string tokens, regular key color, and a readable scalar accent in the actual Source excerpts instead.
