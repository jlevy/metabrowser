---
type: is
id: is-01mapwy92qpgp6vrqs39d63vzp
title: "Cache isolation Phase 1: format-keyed provider paths, so no build meets another's catalog"
kind: task
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappvjc20vbekjgag0p1wmgm
hold: null
hold_until: null
created_at: 2026-12-25T15:26:03.351Z
updated_at: 2026-12-27T15:41:49.663Z
started_at: 2026-12-25T20:27:45.061Z
closed_at: 2026-12-26T01:06:48.398Z
close_reason: Merged in https://github.com/jlevy/metabrowser/pull/1236
resolution: null
duplicate_of: null
---
As specified in docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md, Implementation Plan.

## Notes

Status, 2026-12-25 20:30 UTC. Implemented in four commits, based on c9d5739ae, in draft https://github.com/jlevy/metabrowser/pull/1236 (branch claude/cache-format-isolation): the spec, tests moved to the path helpers, one store per provider format (sources/<slug>/provider/<format-id>/), and the spec's record of Phase 1.

It must not merge alone: a new format's store starts empty, so an offline first open after an upgrade would show nothing where saved pull requests are shown today. It lands in one pull request with the carry-over in mb-ktdy.

Before it merges: tests of the whole change, a rebase onto main, an independent review, CI.
