---
type: is
id: is-01mb6bwxkyt9bcn6vtqf00ce7g
title: Eliminate Code Analysis loading flicker and initial directory crawl reload storm
kind: bug
status: open
priority: 1
version: 1
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
created_at: 2026-12-31T15:36:03.964Z
updated_at: 2026-12-31T15:36:03.964Z
---
During initial directory walk on a fresh server, mb.onInventoryChange fires every ~1-2s and triggers fetchData({ fresh: true }) -> retireAll(), blanking the entire Code tab and spawning 22+ concurrent fdu/git scans. Also keep rendered content in place during same-scope refreshes and avoid Code River flipping axes mid-hydration.
