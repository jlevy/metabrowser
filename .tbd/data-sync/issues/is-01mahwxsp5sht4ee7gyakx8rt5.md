---
type: is
id: is-01mahwxsp5sht4ee7gyakx8rt5
title: Checkpoint SQLite WAL passively after pull_catalog.py _upgrade so header[60:64] matches user_version
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m7x1jaewjm2pnxm8dnmnqdtq
created_at: 2026-12-23T16:49:35.428Z
updated_at: 2026-12-23T16:49:35.428Z
---
_inspect_catalog_header reads SQLite main file header bytes header[60:64] on cold open before WAL replay; after an uncheckpointed upgrade this can lag behind PRAGMA user_version (observed reporting schema 6 on cold open while WAL was schema 8). Run a passive WAL checkpoint after _upgrade commits and pin with a test in tests/test_github_pull_list.py.
