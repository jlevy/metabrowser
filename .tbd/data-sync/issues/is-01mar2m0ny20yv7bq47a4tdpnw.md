---
type: is
id: is-01mar2m0ny20yv7bq47a4tdpnw
title: Contributors gives a co-author-only row the commit author's GitHub account
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T02:24:32.957Z
updated_at: 2026-12-26T02:24:32.957Z
---
Seen in Chromium against the real server, 2026-12-26, the same on main. A contributor known only as a co-author has the author's commit as its sample, so it takes that author's answer: one was called Unlinked on another person's answer, and another was merged into someone else's account. The sample commit identifies its author, never its co-authors.
