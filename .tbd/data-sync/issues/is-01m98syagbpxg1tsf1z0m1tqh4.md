---
type: is
id: is-01m98syagbpxg1tsf1z0m1tqh4
title: Allow Finder metadata in Metabrowser cache cleanup
kind: bug
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-08-11-open-repo-from-git-url.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1115
    at: 2026-12-07T18:36:15.507Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7x1jaewjm2pnxm8dnmnqdtq
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-15T22:39:41.285Z
created_at: 2026-12-07T17:48:35.208Z
updated_at: 2026-12-15T22:39:41.285Z
started_at: 2026-12-07T17:48:46.236Z
closed_at: 2026-12-15T22:39:41.285Z
close_reason: "Reviewed (Reviews A & B), fixed A1-A4/B1-B3, passed CI run 49664385249, and merged PR #1115 into main"
resolution: null
duplicate_of: null
---
Implement jlevy/tbd#382 (https://github.com/jlevy/tbd/issues/382) in Metabrowser. Treat only regular owner-controlled .DS_Store files at the cache root, sources, and repos as harmless bookkeeping. Preserve admission and exact-selection planning, avoid introducing inventory uncertainty, and retain current safety checks for other entries and same-name symlinks or directories. Cover the CLI and add a changelog fragment.

## Notes

Commit 22ae7f2bc7295be069c4c52bae45904b7b75a5b7 on codex/metabrowser-cache-finder-metadata implements https://github.com/jlevy/tbd/issues/382. The six-file change covers all three placements, size accounting, preview and apply, and the link, ownership, mode, mount and ACL boundaries of the existing maintenance walker.

Focused validation passed 36 maintenance tests, including Finder cases and a real macOS foreign-write ACL. An independent senior review found no blockers. Local lint, types, browser parity, package builds, clean install, audits, and a 387-command golden shard passed. The broader local test run was interrupted and an independent local shard hit a timeout in the existing parity-table test.

Metabrowser PR https://github.com/jlevy/metabrowser/pull/1115 passed its exact-head GitHub Actions run https://github.com/jlevy/metabrowser/actions/runs/47892309428, including all four unit shards, all three golden and serial shards, both admitted-Git shards, distribution and lint. The PR and guided review are ready for sign-off.
