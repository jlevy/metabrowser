---
type: is
id: is-01m8w1zsrwqb0cw1pdpb3x444f
title: Keep the Darwin cache and offline gates compatible with the process guardian
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1018
    at: 2026-12-02T20:34:45.826Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tqbmhvtrxqb1fkasgrtp3h
hold: null
hold_until: null
review: null
created_at: 2026-12-02T18:59:04.603Z
updated_at: 2026-12-02T22:00:58.318Z
started_at: 2026-12-02T18:59:14.312Z
closed_at: 2026-12-02T22:00:58.308Z
close_reason: "Merged in Metabrowser PR #1018 at 7f865264692a5207ecdf0bdc6390e5f64df201c2 after the guided review and exact CLI and macOS checks passed."
resolution: null
duplicate_of: null
---
The macOS process guardian already on main wraps Git and gh at spawn and terminates tool groups when their owner dies. Exercise the real tool command in the offline test and verify the fetch lock and refs after a killed macOS server, while preserving the inherited-lock test on other platforms.
