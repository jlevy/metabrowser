---
type: is
id: is-01m8wsrfwj0jqghc30bxsf8zrx
title: Chrome shard hits its deadline after all tests pass
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-03T01:54:30.929Z
updated_at: 2026-12-03T01:54:30.929Z
---
Main CI 47014204196 at fd1beafda5920f07019eb1f51512888a357b8e9d job 143939585928 was cancelled at its seven-minute job deadline. The cancelled log nevertheless recorded all 21 tests passed; pytest took 360.76 seconds after setup. Track as runner headroom, separate from the tooltip assertion mb-y7lw. Retry this failed shard once after the run completes, then measure a comparable Chrome shard p90 before any timeout or fixture change.
