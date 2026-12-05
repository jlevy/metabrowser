---
type: is
id: is-01m91qsmecxqhjwnjcsvjrzm9j
title: Keep large agent homes usable while indexing
kind: bug
status: closed
priority: 2
version: 6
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
review: null
created_at: 2026-12-04T23:56:23.372Z
updated_at: 2026-12-05T00:52:00.192Z
started_at: 2026-12-04T23:56:37.519Z
closed_at: 2026-12-05T00:52:00.191Z
close_reason: Verified both live dashboard and plain conversation on the 536k-file Codex home during indexing. Focused Chrome and lifecycle tests passed. Final head 514f1d83 passed all 28 hosted checks in run 47455468019. Local full gate was stopped after repeated unrelated Git-fixture timeouts. Deferred JSONL projection remains tracked in mb-df5u.
resolution: null
duplicate_of: null
---
Profile cold Codex home and deep session startup on a 500k-plus file tree. Separate shell and useful paint from background file inventory and agent catalog completion, retain progress and normal Files behavior, and provide a reusable performance measurement path and regression coverage.

## Notes

Final preview at commit 514f1d83 served the real Codex dashboard, live meter, and selected conversation while the file index was still scanning. First baseline selected transcript showed rows at 36.8 s with catalog retries. A corrected direct conversation data read returned 40 rows in 49 ms with both indexes active. Measured file walk: 536,665 files in 373.579 s. The agent catalog eventually summarized 26,236 sessions. A fresh Chrome profile with indexes already built showed FCP at 652 ms, Files rows at 700 ms, dashboard frame at 945 ms, preview settled at 1014 ms, and live roster at 1139 ms. Controlled startup and nested conversation Chrome tests passed. Indexed-only rollouts retain catalog lineage. Defer the separate 3.5 MB JSONL projection via mb-df5u.
