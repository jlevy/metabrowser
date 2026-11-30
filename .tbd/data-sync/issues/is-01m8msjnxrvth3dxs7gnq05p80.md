---
type: is
id: is-01m8msjnxrvth3dxs7gnq05p80
title: Correct SDK documentation for the Values first-draw budget
kind: bug
status: closed
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/969#pullrequestreview-6105316140
    at: 2026-11-29T23:20:41.737Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8mqcvkx3az47cke8ghzghfn
hold: null
hold_until: null
created_at: 2026-11-29T23:17:25.040Z
updated_at: 2026-11-30T00:41:42.049Z
started_at: 2026-11-29T23:20:40.984Z
closed_at: 2026-11-30T00:41:42.048Z
close_reason: "PR #969 merged as 8edcaa790a70dba69cadcb63cd52504d405a0c6d from reviewed head c6a4b5966ab934e360c26cca6301379c81dceb27. Astra Review B approved. Exact standard CI 46323960176, full verify 46324051198, and prior current main CI 46325948829 passed. Exact browser and native WebKit checks verified the layout."
resolution: null
duplicate_of: null
---
Review A2 on PR #969 found the declaration still counts headers and paging controls. Match the planner and plugin guide by documenting that only data rows, including the Tree root, count.
