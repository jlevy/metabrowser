---
type: is
id: is-01maqnmb8n8vcwz9fhgsk36kvn
title: A second read of the GitHub catalog can drop another thread's SQLite lock
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T22:37:32.309Z
updated_at: 2026-12-25T22:37:32.309Z
---
Reported 2026-12-25 by the author of https://github.com/jlevy/metabrowser/pull/1236 from a SQLite check; not yet reproduced against a real server. POSIX file locks belong to the process, so when one thread opens and closes a database file to look at it, the locks of a read another thread has open on that file are dropped. On main this can cross on the unpooled catalog read: one answer could be wrong, and nothing wrong is saved. PR 1236 makes its reads of an earlier version's store take turns, and leaves this path as it is. First reproduce it, then audit every place that opens a database file outside the pool.
