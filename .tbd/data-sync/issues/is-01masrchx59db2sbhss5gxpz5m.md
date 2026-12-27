---
type: is
id: is-01masrchx59db2sbhss5gxpz5m
title: Two writers replacing one damaged catalog can remove the first one's new catalog and its rows
kind: bug
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T18:04:11.557Z
updated_at: 2026-12-27T15:41:44.352Z
---
Two writers that both meet a catalog SQLite cannot read both replace it, and the second removes the first one's new catalog with the rows the first wrote in it.

Found by review C of PR 1257 (as older than that layer) and confirmed by reading and by a reproduction on `claude/fixes-5-pool-close`.

**Where:** `_replacing_damage` and `_replace_path` in `src/metabrowser/builtin_plugins/github/pull_catalog.py`, and `LocalSqlitePool.replace_database` in `src/metabrowser/cache/local_sqlite.py`. Nothing checks again, under the maintenance `DirLock`, that the file at the name is still the one that was found damaged.

**Sequence:** writers A and B (two threads, or two processes) each run a write, and each meets `CatalogDamagedError` on the same file. A takes the `DirLock`, publishes an empty catalog, lets the lock go, and writes its rows. B then takes the lock and publishes another empty catalog over A's.

**Reproduction (one process, sequential):** damage the catalog with bytes that are no database. Have B call `write_pull_statuses` for pull 8, with `_replace_path` wrapped so that on its first call, before the real replacement, A's `write_pull_statuses` for pull 7 runs whole. A's status 7 reads back after A. After B, status 7 is gone and status 8 is there, and there were two replacements.

**Why this is not a few lines:** `replace_database` cannot tell damage by itself. A sound check needs one of these:
- The identity of the file the failed write had open. The pool's slot holds that identity, but threads share the slot, and A's reopen overwrites it before B looks. An `lstat` before every write would cost a stat on every catalog write, and still leaves a window.
- A check of the contents under the lock. Header damage (empty, not SQLite) is cheap to check again. Damage a statement found (`SQLITE_CORRUPT`) needs a whole `integrity_check` under the `DirLock`, or a run of the write under the lock, which is a lock-held variant of the replacement.

**Harm:** the catalog is disposable, so what is lost is fetched again. A publisher that expected A's checkpoint is superseded and reads again.
