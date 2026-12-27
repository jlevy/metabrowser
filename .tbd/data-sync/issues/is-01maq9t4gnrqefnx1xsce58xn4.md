---
type: is
id: is-01maq9t4gnrqefnx1xsce58xn4
title: A Pulls view asked for before the list has content is dropped and never sent again
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T19:10:59.093Z
updated_at: 2026-12-27T15:41:44.352Z
closed_at: 2026-12-25T21:20:55.860Z
close_reason: An artifact of the prefetch rig's pulls-refresh stub. With the stub answering as the real server does it does not reproduce, and no browser run showed it.
resolution: null
duplicate_of: null
---
Seen in the prefetch session's rig while fixing mb-e3uu: pulls-panel.js prepareVisible drops a view while the list has no generation or content (at 60 s there, while the list refreshes), and no later render sends it again, so the rows in view wait for the background walk or a scroll.

## Notes

2026-12-25: likely a false alarm. The rig's pulls-refresh stub answered with a generation-less envelope, which by reading the server never does over a listed catalog. With the stub corrected it does not reproduce in the rig, and a reviewer could not make it happen in a browser. To be closed once the ruling described in mb-e3uu confirms it.
