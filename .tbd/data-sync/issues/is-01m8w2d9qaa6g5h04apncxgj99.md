---
type: is
id: is-01m8w2d9qaa6g5h04apncxgj99
title: Avoid repeated cold-checkout resolution and quadratic cache protection checks
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1018
    at: 2026-12-02T20:34:46.188Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tqbmhvtrxqb1fkasgrtp3h
hold: null
hold_until: null
review: null
created_at: 2026-12-02T19:06:26.921Z
updated_at: 2026-12-02T22:00:58.330Z
started_at: 2026-12-02T19:06:38.557Z
closed_at: 2026-12-02T22:00:58.330Z
close_reason: "Merged in Metabrowser PR #1018 at 7f865264692a5207ecdf0bdc6390e5f64df201c2 after the guided review and exact CLI and macOS checks passed."
resolution: null
duplicate_of: null
---
Astra found two performance regressions in cache cleanup review. Reuse metadata discovery for checkouts with no cache, with a fresh lookup when storage appears. Index selected path prefixes so protecting recorded repository paths scales with the number of records and the bounded depth of each path.
