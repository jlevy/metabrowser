---
type: is
id: is-01m8wm06bj86rf6jzdfayebg77
title: Main CI unit shard exceeds its seven-minute job deadline
kind: bug
status: open
priority: 1
version: 1
labels: []
dependencies: []
created_at: 2026-12-03T00:13:51.858Z
updated_at: 2026-12-03T00:13:51.858Z
---
Main run 46997830716 at ff8e2b24 had all other jobs pass and the Python 3.12 unit shard 2/2 cancelled past 99% without a failing test at its seven-minute deadline. Retry the shard once to distinguish a transient runner slowdown from insufficient headroom. If it recurs use test timings to balance the shard or fix the slow case.
