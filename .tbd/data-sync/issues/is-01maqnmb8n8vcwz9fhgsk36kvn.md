---
type: is
id: is-01maqnmb8n8vcwz9fhgsk36kvn
title: A second read of the GitHub catalog can drop another thread's SQLite lock
kind: bug
status: closed
priority: 3
version: 10
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
review: null
created_at: 2026-12-25T22:37:32.309Z
updated_at: 2026-12-27T16:05:44.608Z
started_at: 2026-12-26T01:07:52.623Z
closed_at: 2026-12-27T16:05:44.608Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Reported 2026-12-25 by the author of https://github.com/jlevy/metabrowser/pull/1236 from a SQLite check; not yet reproduced against a real server. POSIX file locks belong to the process, so when one thread opens and closes a database file to look at it, the locks of a read another thread has open on that file are dropped. On main this can cross on the unpooled catalog read: one answer could be wrong, and nothing wrong is saved. PR 1236 makes its reads of an earlier version's store take turns, and leaves this path as it is. First reproduce it, then audit every place that opens a database file outside the pool.

## Notes

Reproduced 2026-12-26 on main 19312d51b, with the product's own functions. An answer can hold one publication's revision and counts with a later one's rows. The next read is right, and nothing was found that saves the wrong one.

It needs two servers on one cache, a reading server that has not written that repository's catalog since it started, two of its reads overlapping, and the other server checkpointing or closing within that read (about a millisecond). At about 170 commits a second, with three reader threads: 4 wrong of 23,142 reads and 7 of 65,160. One thread: 0 of 65,351. With real servers the lock drop was seen under strace, but no wrong answer.

Decision: fix in the pool. Unpooled reads of one database take turns within a process, which also replaces pull_catalog._alone_at. Tried as a wrapper: 0 wrong of 98,752 reads. If it proves risky it is dropped, because the bug is so rare.


2026-12-26: done in local commit fd4ba8348 on work/cache-tidy, not pushed; independent review running. One reentrant turn per database, waits bounded at 5 s, _alone_at removed. 7 of its 10 tests fail without the turn; 0 wrong answers in 46,009 and 41,678 reads under stress. The PR follows https://github.com/jlevy/metabrowser/pull/1237. The sibling fault, a pool close beside other users, is mb-52ra.

Review, 2026-12-26: ready, no must-fix. Before the PR: an expired turn wait must not read as not_cached (S1), a write waits for the turn as long as for the store's lock (S2), a test for counting before waiting (S3), a snapshot is counted (S4). It now goes ahead of the refresh fixes.

2026-12-26, later: rebased on main 05df6ab6b with all four points answered; local branch work/cache-tidy-2. A catalog in use is now answered 503 cache_busy, not "nothing saved". Second review running before the PR.

Second review, 2026-12-26: one must-fix. The Issues list and the filtered Pull requests page take the busy answer (plugin_error) for a list, so this branch lands after mb-3llw and mb-uuta, which add the guard. Also being fixed: a double wait per list answer, page HTML waiting on a store in use, a dead writer's journal read as in use for good, and clear-the-cache advice for this build's own store.
