---
type: is
id: is-01marhnbfs20nv44ftwygxxwe5
title: Saved GitHub data reset during a job leaves contributor rows without accounts
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T06:47:25.432Z
updated_at: 2026-12-27T15:41:44.352Z
---
Found 2026-12-26 in a real browser, on main too: resetting saved data while a contributors job runs never recovers by itself; the reader's Refresh does it, a tab switch does not.
