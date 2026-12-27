---
type: is
id: is-01masmanwve3jv6hv8q3n3wk1r
title: Answer one pull request or issue 503 cache_busy while its catalog is in use, as the lists do
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T16:53:15.803Z
updated_at: 2026-12-27T15:41:44.352Z
---
From review A, finding A2 (Low), on pull request #1256 (layer 4 of the fixes stack):
https://github.com/jlevy/metabrowser/pull/1256#pullrequestreview-6515620121

Outside a shared wait, `_read` in `builtin_plugins/github/pull_catalog.py` raises
`ReadRaceError` for a catalog in use, and the lenient readers turn it into their default:
`catalog_member`, and `catalog_read_v5`, `_v7`, `_v9` and `_snapshot`. Since #1256, any
slow read of the same catalog by another thread of the process makes a cold read fail
after `COLD_READ_TURN_WAIT_S`, not only an owner writing on every try.

A pull request page then loses the kept status and the catalog's verdict
(`pull_route.py`, around the `catalog_member` read), and an issue page the same
(`issue_route.py`). Theirs is the empty answer that leads to a GitHub fetch.

Work: give the single pull request answer (`GET pull`) and the single issue answer
(`GET issue`) the lists' treatment: their reads in one `catalog_wait.one_wait()`, and an
answer of `503 cache_busy` (`CatalogBusyError`) when the catalog stays in use, with its
golden and parity rows. Check that their jobs decide again (`decide_again`) as the
lists' do. Releases, Activity, Contributors and Quick Search are lower stakes (they show
their empty state until the next poll) and can follow.

The comment beside `COLD_READ_TURN_WAIT_S` in `cache/local_sqlite.py` and
`arch-plugin-github.md` ("A catalog in use") say which readers keep the rule today.
