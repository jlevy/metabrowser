---
type: is
id: is-01m8w9xqwd8s9v5qm2p9v6pc84
title: Isolate the root-kind Chrome test from the user's repository cache
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1018
    at: 2026-12-02T21:24:33.774Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tqbmhvtrxqb1fkasgrtp3h
hold: null
hold_until: null
review: null
created_at: 2026-12-02T21:17:45.735Z
updated_at: 2026-12-02T22:00:58.362Z
started_at: 2026-12-02T21:18:05.841Z
closed_at: 2026-12-02T22:00:58.362Z
close_reason: "Merged in Metabrowser PR #1018 at 7f865264692a5207ecdf0bdc6390e5f64df201c2 after the guided review and exact CLI and macOS checks passed."
resolution: null
duplicate_of: null
---
The root-kind Chrome test set a temporary configuration directory but inherited the repository cache for its checkout server. GitHub pull-list prefetch could initialize or migrate the user's real cache. Give each server an explicit fixture cache, and verify the surrounding cache remains unchanged.

## Notes

Reproduced with an isolated f03 fixture. Before the fix, the root-kind Chrome test
migrated the surrounding cache to f04 and wrote the fixture pull-list refresh record.
After configuring a private test cache, the same Chromium session passed with the
surrounding cache byte-for-byte unchanged. The mirror fixture keeps its own cache.
