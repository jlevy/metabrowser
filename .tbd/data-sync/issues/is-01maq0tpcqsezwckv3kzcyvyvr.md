---
type: is
id: is-01maq0tpcqsezwckv3kzcyvyvr
title: A pull page over a newer catalog on a checkout first shows only Fetch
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
created_at: 2026-12-25T16:34:00.215Z
updated_at: 2026-12-26T01:07:51.807Z
started_at: 2026-12-26T01:07:51.807Z
---
Observed in review of Stack 1230, not investigated: on the checkout stand-in with a catalog whose user_version is newer than this build, /pull/10 first offers only Fetch and asks nothing until pressed, while a mirror shows the newer-cache failure at once. Expected: the same honest notice with Reset saved data on both.
