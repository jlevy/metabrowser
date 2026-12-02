---
type: is
id: is-01m8w98e2zty4rtfsgmjfmc75r
title: Give actionable upgrade guidance for a newer cache format
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1018
    at: 2026-12-02T21:07:21.883Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tqbmhvtrxqb1fkasgrtp3h
hold: null
hold_until: null
review: null
created_at: 2026-12-02T21:06:07.582Z
updated_at: 2026-12-02T22:00:58.354Z
started_at: 2026-12-02T21:07:21.203Z
closed_at: 2026-12-02T22:00:58.354Z
close_reason: "Merged in Metabrowser PR #1018 at 7f865264692a5207ecdf0bdc6390e5f64df201c2 after the guided review and exact CLI and macOS checks passed."
resolution: null
duplicate_of: null
---
A released metab 0.15.0 encountered a cache advanced to f04 by a development build. Keep the safe future-format refusal, give the uv upgrade command for PyPI installs, explain when the newer development build is required, and report the same mismatch from doctor.
