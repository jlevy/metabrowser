---
type: is
id: is-01m8mtkcxqvbdgk0sx0r1cf70t
title: Check regular key paint and highlighted values in fenced Source
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8mq2vcfzvkagknfahh27qps
hold: null
hold_until: null
created_at: 2026-11-29T23:35:17.173Z
updated_at: 2026-11-29T23:36:02.894Z
started_at: 2026-11-29T23:36:02.892Z
---
PR #967 exact-head CI run 46323248431, Chrome shard 5/6. The shared table acceptance check expected YAML and JSON keys to differ from the surrounding code color. Require semantic key/string tokens, regular key color, and a readable scalar accent in the actual Source excerpts instead.
