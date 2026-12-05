---
type: is
id: is-01m91qsmecxqhjwnjcsvjrzm9j
title: Keep large agent homes usable while indexing
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-05T00:20:34.577Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8yr5x0x42rba6z349yhjg4n
hold: null
hold_until: null
created_at: 2026-12-04T23:56:23.372Z
updated_at: 2026-12-05T00:20:34.616Z
started_at: 2026-12-04T23:56:37.519Z
---
Profile cold Codex home and deep session startup on a 500k-plus file tree. Separate shell and useful paint from background file inventory and agent catalog completion, retain progress and normal Files behavior, and provide a reusable performance measurement path and regression coverage.

## Notes

Real Codex home: 536,642 indexed files on the prior preview. Baseline selected transcript: first conversation rows 36.8 s after navigation on one cold trace, and a catalog-related 409 retry. The updated direct-session and conversation routes returned in 48 and 49 ms with the catalog still scanning and the file index at 122,622 entries. Verified the new dashboard and selected conversation in the browser while both scans were in progress. A large JSONL envelope remains on the selected-file loading path; track deferring it with mb-df5u.
