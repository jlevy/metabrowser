---
type: is
id: is-01mappvjc20vbekjgag0p1wmgm
title: Implement seamless invalid-cache auto-refetch and multi-version cache isolation
kind: task
status: open
priority: 1
version: 2
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T13:39:43.105Z
updated_at: 2026-12-25T13:44:12.237Z
---
Replace manual Reset saved data friction with seamless automatic refetch for disposable incompatible caches while preventing ping-pong rebuilds when concurrent Metabrowser versions share a cache directory.

## Notes

Depends on mb-3wyd spec. Implement auto-refetch for disposable incompatible caches and eliminate manual Reset saved data friction without ping-pong rebuilds between concurrent Metabrowser versions. Note: pull_catalog.py currently intentionally raises NewerCatalogError (never replaces) to avoid rebuild wars; check comments lines 23-35.
