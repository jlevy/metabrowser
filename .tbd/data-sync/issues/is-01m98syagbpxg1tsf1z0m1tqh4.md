---
type: is
id: is-01m98syagbpxg1tsf1z0m1tqh4
title: Allow Finder metadata in Metabrowser cache cleanup
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-08-11-open-repo-from-git-url.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7x1jaewjm2pnxm8dnmnqdtq
hold: null
hold_until: null
created_at: 2026-12-07T17:48:35.208Z
updated_at: 2026-12-07T17:48:46.238Z
started_at: 2026-12-07T17:48:46.236Z
---
Implement jlevy/tbd#382 (https://github.com/jlevy/tbd/issues/382) in Metabrowser. Treat only regular owner-controlled .DS_Store files at the cache root, sources, and repos as harmless bookkeeping. Preserve admission and exact-selection planning, avoid introducing inventory uncertainty, and retain current safety checks for other entries and same-name symlinks or directories. Cover the CLI and add a changelog fragment.
