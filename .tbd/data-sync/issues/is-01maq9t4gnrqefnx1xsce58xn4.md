---
type: is
id: is-01maq9t4gnrqefnx1xsce58xn4
title: A Pulls view asked for before the list has content is dropped and never sent again
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T19:10:59.093Z
updated_at: 2026-12-25T19:10:59.093Z
---
Seen in the prefetch session's rig while fixing mb-e3uu: pulls-panel.js prepareVisible drops a view while the list has no generation or content (at 60 s there, while the list refreshes), and no later render sends it again, so the rows in view wait for the background walk or a scroll.
