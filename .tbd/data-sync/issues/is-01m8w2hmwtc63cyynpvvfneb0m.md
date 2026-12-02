---
type: is
id: is-01m8w2hmwtc63cyynpvvfneb0m
title: Hold the cache lease for plugin workers that inherit an open path
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1018
    at: 2026-12-02T20:34:46.563Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tqbmhvtrxqb1fkasgrtp3h
hold: null
hold_until: null
review: null
created_at: 2026-12-02T19:08:49.432Z
updated_at: 2026-12-02T22:00:58.338Z
started_at: 2026-12-02T19:09:10.675Z
closed_at: 2026-12-02T22:00:58.338Z
close_reason: "Merged in Metabrowser PR #1018 at 7f865264692a5207ecdf0bdc6390e5f64df201c2 after the guided review and exact CLI and macOS checks passed."
resolution: null
duplicate_of: null
---
The cache worker helper must carry leases already held by its caller across server shutdown, including workers that close over a cache path and never reopen the cache themselves. Keep removal fenced until the worker exits.
