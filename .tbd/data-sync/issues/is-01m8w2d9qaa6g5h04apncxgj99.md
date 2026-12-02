---
type: is
id: is-01m8w2d9qaa6g5h04apncxgj99
title: Avoid repeated cold-checkout resolution and quadratic cache protection checks
kind: bug
status: in_progress
priority: 2
version: 3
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
created_at: 2026-12-02T19:06:26.921Z
updated_at: 2026-12-02T20:34:46.188Z
started_at: 2026-12-02T19:06:38.557Z
---
Astra found two performance regressions in cache cleanup review. Reuse metadata discovery for checkouts with no cache, with a fresh lookup when storage appears. Index selected path prefixes so protecting recorded repository paths scales with the number of records and the bounded depth of each path.
