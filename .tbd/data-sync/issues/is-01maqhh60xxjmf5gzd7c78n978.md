---
type: is
id: is-01maqhh60xxjmf5gzd7c78n978
title: The cache probe fails in a process with more than 1,024 open files
kind: bug
status: in_progress
priority: 3
version: 2
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:25:54.332Z
updated_at: 2026-12-26T01:07:52.351Z
started_at: 2026-12-26T01:07:52.351Z
---
cache/probe.py waits with select.select, which raises ValueError for a descriptor past 1,023. The failure is not remembered, so every later cache open in that process fails. Reproduced 2026-12-25 on main by calling the probe with 1,100 descriptors open and a raised limit. A normal server holds about 40 to 55 and probes once, early, so it does not reach this; tests or an embedder opening many homes can. Fix: select.poll, as git/_darwin_group_bootstrap.py does.
