---
type: is
id: is-01maqnmb8n8vcwz9fhgsk36kvn
title: A second read of the GitHub catalog can drop another thread's SQLite lock
kind: bug
status: in_progress
priority: 3
version: 3
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T22:37:32.309Z
updated_at: 2026-12-26T02:00:50.951Z
started_at: 2026-12-26T01:07:52.623Z
---
Reported 2026-12-25 by the author of https://github.com/jlevy/metabrowser/pull/1236 from a SQLite check; not yet reproduced against a real server. POSIX file locks belong to the process, so when one thread opens and closes a database file to look at it, the locks of a read another thread has open on that file are dropped. On main this can cross on the unpooled catalog read: one answer could be wrong, and nothing wrong is saved. PR 1236 makes its reads of an earlier version's store take turns, and leaves this path as it is. First reproduce it, then audit every place that opens a database file outside the pool.

## Notes

Reproduced 2026-12-26 on main 19312d51b, with the product's own functions. An answer can hold one publication's revision and counts with a later one's rows. The next read is right, and nothing was found that saves the wrong one.

It needs two servers on one cache, a reading server that has not written that repository's catalog since it started, two of its reads overlapping, and the other server checkpointing or closing within that read (about a millisecond). At about 170 commits a second, with three reader threads: 4 wrong of 23,142 reads and 7 of 65,160. One thread: 0 of 65,351. With real servers the lock drop was seen under strace, but no wrong answer.

Decision: fix in the pool. Unpooled reads of one database take turns within a process, which also replaces pull_catalog._alone_at. Tried as a wrapper: 0 wrong of 98,752 reads. If it proves risky it is dropped, because the bug is so rare.
