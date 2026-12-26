---
type: is
id: is-01mappvjc20vbekjgag0p1wmgm
title: Implement seamless invalid-cache auto-refetch and multi-version cache isolation
kind: task
status: in_progress
priority: 1
version: 12
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
child_order_hints:
  - is-01mapwy92qpgp6vrqs39d63vzp
  - is-01mapwya1kdjx50kfyw1atkv13
  - is-01mapwyawphm420ptwr4y39xcb
  - is-01mapwybsbg74gb3vw3rzxn0xf
  - is-01mapwycpbfb92ym90zazrhm9y
  - is-01mapwydmwp6p48p9tbxks6ykv
  - is-01maqy5tph8tpw12c5qpy0zvzd
hold: null
hold_until: null
created_at: 2026-12-25T13:39:43.105Z
updated_at: 2026-12-26T01:06:53.776Z
started_at: 2026-12-25T15:26:09.374Z
---
Replace manual Reset saved data friction with seamless automatic refetch for disposable incompatible caches while preventing ping-pong rebuilds when concurrent Metabrowser versions share a cache directory.

## Notes

Depends on mb-3wyd spec. Implement auto-refetch for disposable incompatible caches and eliminate manual Reset saved data friction without ping-pong rebuilds between concurrent Metabrowser versions. Note: pull_catalog.py currently intentionally raises NewerCatalogError (never replaces) to avoid rebuild wars; check comments lines 23-35.

From the review of stack 1230 (2026-12-25): Reset saved data discards the whole repository cache. On a machine running two builds that is the newer build's data, and Overview, Pulse, Activity and Contributors now offer it too. Isolation should make that button unnecessary for newer_cache. Reproduce newer_cache by raising PRAGMA user_version on the fixture's pulls/catalog.sqlite3 while its server is stopped.
