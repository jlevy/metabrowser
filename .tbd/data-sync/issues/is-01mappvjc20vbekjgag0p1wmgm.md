---
type: is
id: is-01mappvjc20vbekjgag0p1wmgm
title: Implement seamless invalid-cache auto-refetch and multi-version cache isolation
kind: task
status: open
priority: 1
version: 4
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T13:39:43.105Z
updated_at: 2026-12-25T14:57:24.158Z
---
Replace manual Reset saved data friction with seamless automatic refetch for disposable incompatible caches while preventing ping-pong rebuilds when concurrent Metabrowser versions share a cache directory.

## Notes

Depends on mb-3wyd spec. Implement auto-refetch for disposable incompatible caches and eliminate manual Reset saved data friction without ping-pong rebuilds between concurrent Metabrowser versions. Note: pull_catalog.py currently intentionally raises NewerCatalogError (never replaces) to avoid rebuild wars; check comments lines 23-35.

From the review of stack 1230 (2026-12-25): Reset saved data discards the whole repository cache. On a machine running two builds that is the newer build's data, and Overview, Pulse, Activity and Contributors now offer it too. Isolation should make that button unnecessary for newer_cache. Reproduce newer_cache by raising PRAGMA user_version on the fixture's pulls/catalog.sqlite3 while its server is stopped.
