---
type: is
id: is-01mappvjc20vbekjgag0p1wmgm
title: Implement seamless invalid-cache auto-refetch and multi-version cache isolation
kind: task
status: in_progress
priority: 1
version: 15
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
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
updated_at: 2026-12-27T15:41:46.155Z
started_at: 2026-12-25T15:26:09.374Z
---
Replace manual Reset saved data friction with seamless automatic refetch for disposable incompatible caches while preventing ping-pong rebuilds when concurrent Metabrowser versions share a cache directory.

## Notes

Depends on mb-3wyd spec. Implement auto-refetch for disposable incompatible caches and eliminate manual Reset saved data friction without ping-pong rebuilds between concurrent Metabrowser versions. Note: pull_catalog.py currently intentionally raises NewerCatalogError (never replaces) to avoid rebuild wars; check comments lines 23-35.

From the review of stack 1230 (2026-12-25): Reset saved data discards the whole repository cache. On a machine running two builds that is the newer build's data, and Overview, Pulse, Activity and Contributors now offer it too. Isolation should make that button unnecessary for newer_cache. Reproduce newer_cache by raising PRAGMA user_version on the fixture's pulls/catalog.sqlite3 while its server is stopped.



Root cause observed 2026-12-25 in live event log events-20261225T132345Z-p4947-000.jsonl: concurrent newer build wrote catalog schema 9 into shared cache while this branch reads up to schema 8, producing newer_cache across repo_metadata, contributors, pull_list, pull_record, and pull_files. Immediate UI fix implemented on mb-qh1j (Stack #1230 layer 3). Remaining: design spec (mb-3wyd), seamless refetch + multi-version cache isolation (mb-9oao), and full loading-honesty audit (mb-bpx2).


Status, 2026-12-25 20:30 UTC.

Merged to main, CI green at b58ec20d4:
- https://github.com/jlevy/metabrowser/pull/1228 (mb-svt7), https://github.com/jlevy/metabrowser/pull/1229 (mb-1wly), https://github.com/jlevy/metabrowser/pull/1231 (mb-qh1j, one Reset saved data for every view)
- https://github.com/jlevy/metabrowser/pull/1233 (mb-bpx2, mb-4yq3, mb-erj9, mb-oy3b: loading placeholders only while work is in flight)
- https://github.com/jlevy/metabrowser/pull/1234 (mb-ozr1: test race that turned main red)

Not merged:
- https://github.com/jlevy/metabrowser/pull/1235 (mb-e3uu): on hold for a technical ruling; see that bead.
- Cache isolation Phase 1 and the carry-over of older saved data (mb-al2p, mb-ktdy): draft https://github.com/jlevy/metabrowser/pull/1236 holds the committed half; see those beads.

… [4 lines omitted]
2026-12-26: separate stores and the carry-over are merged (https://github.com/jlevy/metabrowser/pull/1236, main 19312d51b), so versions sharing a cache no longer rebuild or refuse each other's data and Reset clears only the running version's. Held for the maintainer: mb-g4x2 deletes other versions' saved data, automatically after 30 days, so it waits for a decision on T4 and T5 in mb-kju1; mb-tqjx is only needed for it. mb-f6f6 (the rest of the payloads) and mb-6f7f (after the issues stack) come later.
