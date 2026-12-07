---
type: is
id: is-01m98syagbpxg1tsf1z0m1tqh4
title: Allow Finder metadata in Metabrowser cache cleanup
kind: bug
status: in_progress
priority: 2
version: 4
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
created_at: 2026-12-07T17:48:35.208Z
updated_at: 2026-12-07T18:36:15.540Z
started_at: 2026-12-07T17:48:46.236Z
---
Implement jlevy/tbd#382 (https://github.com/jlevy/tbd/issues/382) in Metabrowser. Treat only regular owner-controlled .DS_Store files at the cache root, sources, and repos as harmless bookkeeping. Preserve admission and exact-selection planning, avoid introducing inventory uncertainty, and retain current safety checks for other entries and same-name symlinks or directories. Cover the CLI and add a changelog fragment.

## Notes

Commit 22ae7f2bc7295be069c4c52bae45904b7b75a5b7 on codex/metabrowser-cache-finder-metadata implements https://github.com/jlevy/tbd/issues/382. The six-file change covers all three placements, size accounting, preview and apply, and the link, ownership, mode, mount and ACL boundaries of the existing maintenance walker.

Focused validation passed 36 maintenance tests. The Finder-specific rerun passed 22 cases, including a real macOS foreign-write ACL. An independent review found no blockers. Formatting, lint, type, parity, golden and changelog checks passed. The broader make verify test tier is still running.
