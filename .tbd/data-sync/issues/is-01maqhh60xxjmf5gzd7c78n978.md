---
type: is
id: is-01maqhh60xxjmf5gzd7c78n978
title: The cache probe fails in a process with more than 1,024 open files
kind: bug
status: in_progress
priority: 3
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:25:54.332Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T01:07:52.351Z
---
cache/probe.py waits with select.select, which raises ValueError for a descriptor past 1,023. The failure is not remembered, so every later cache open in that process fails. Reproduced 2026-12-25 on main by calling the probe with 1,100 descriptors open and a raised limit. A normal server holds about 40 to 55 and probes once, early, so it does not reach this; tests or an embedder opening many homes can. Fix: select.poll, as git/_darwin_group_bootstrap.py does.

## Notes

2026-12-26: done in local commits 48d0758cd and 5e7b5010e on work/cache-tidy, not pushed; independent review running. No select.select is left in src, and a ruff ban stops a new one. Its PR follows https://github.com/jlevy/metabrowser/pull/1237.
