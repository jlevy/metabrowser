---
type: is
id: is-01masdyy48n9sfsvgnm3f87rz5
title: "Tidy the SQLite pool's bounded waits: one time per read, none under a shared lock or on the event loop"
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T15:01:59.560Z
updated_at: 2026-12-27T15:41:44.352Z
---
Left over from mb-52ra (close a database before giving it another slot), found by its independent review on 2026-12-26. None of these loses or damages data. All are in src/metabrowser/cache/local_sqlite.py unless another file is named.

1. One time for a whole read. A read whose caller gives no `turn_until` starts a new wait at each step: up to SLOT_WAIT_S (10 s) in `read_connection` for a close or a writer's first open, as much again in `_enter_ephemeral_read`, and COLD_READ_TURN_WAIT_S (5 s) for its turn. In the worst order that is 25 s, and a `_close_unusable` in between can add SLOT_WAIT_S. Work out one time when the read begins and hand it down, as a caller's `turn_until` is handed down today. The answers about a list give a time (`builtin_plugins/github/catalog_wait.py`); the reads of one pull request's or issue's page do not.

2. No such wait under a lock that others need, or on the event loop. `index_for` and `_reset` in builtin_plugins/softschema/indexer.py call `CollectionIndex.stop` while they hold the module's `_LOCK`. The close in it can wait SLOT_WAIT_S for a refresh that still uses the snapshot, and every other request for an index waits with it. Take the index out under the lock, and stop it afterwards. At the server's end `_on_scope_close` closes the databases on the event loop (`_runtime_cache_use` in server.py), and a use still in progress can hold the loop for SLOT_WAIT_S.

3. `_turns` can go. A database has one slot until its connections are closed, so its turn can be made with the slot. The WeakValueDictionary, `_turn_for`, and the turn's `__weakref__` are then not needed.

4. The branch in `write_connection` for a pooled reader with no pooled writer (`existing_reader`) cannot be reached: a reader is pooled only beside a writer, and `_close_slot` gives both up together. Remove it.

Done when a read held up at each step in turn ends within one SLOT_WAIT_S, a stop that waits does not hold up another index, and both have a staged test.
