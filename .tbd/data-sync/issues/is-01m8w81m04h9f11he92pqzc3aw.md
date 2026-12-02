---
type: is
id: is-01m8w81m04h9f11he92pqzc3aw
title: Wait for the checkout refresh job in the retry timer regression
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1018
    at: 2026-12-02T20:45:55.146Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tqbmhvtrxqb1fkasgrtp3h
hold: null
hold_until: null
review: null
created_at: 2026-12-02T20:44:55.683Z
updated_at: 2026-12-02T22:00:58.345Z
started_at: 2026-12-02T20:45:54.754Z
closed_at: 2026-12-02T22:00:58.345Z
close_reason: "Merged in Metabrowser PR #1018 at 7f865264692a5207ecdf0bdc6390e5f64df201c2 after the guided review and exact CLI and macOS checks passed."
resolution: null
duplicate_of: null
---
The existing test for mb-0tw5 assumed ten event-loop yields scheduled a page refresh. The cache reservation probe now runs off the loop and hosted Python 3.14 observed only the first try before teardown cancelled the second. Use the coordinator's bounded drain and preserve the timing assertions.
