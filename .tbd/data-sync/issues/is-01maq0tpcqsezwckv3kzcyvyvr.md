---
type: is
id: is-01maq0tpcqsezwckv3kzcyvyvr
title: A pull page over a newer catalog on a checkout first shows only Fetch
kind: bug
status: closed
priority: 3
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T16:34:00.215Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T01:07:51.807Z
closed_at: 2026-12-26T05:18:54.128Z
close_reason: Not reachable by an ordinary user, checked 2026-12-26. Since mb-9oao the store directory is named by a format id that includes CATALOG_SCHEMA, so a newer build writes elsewhere (by reading); a newer catalog in the legacy store or another format's store is skipped and the page fetches normally (real browser). Only a hand-edited user_version reproduces it, and the notice then appears by itself within about 2 s.
resolution: null
duplicate_of: null
---
Observed in review of Stack 1230, not investigated: on the checkout stand-in with a catalog whose user_version is newer than this build, /pull/10 first offers only Fetch and asks nothing until pressed, while a mirror shows the newer-cache failure at once. Expected: the same honest notice with Reset saved data on both.
