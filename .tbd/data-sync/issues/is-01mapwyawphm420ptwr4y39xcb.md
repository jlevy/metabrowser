---
type: is
id: is-01mapwyawphm420ptwr4y39xcb
title: "Cache isolation Phase 3: birth and seeding from an older catalog on disk"
kind: task
status: in_progress
priority: 1
version: 4
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappvjc20vbekjgag0p1wmgm
hold: null
hold_until: null
created_at: 2026-12-25T15:26:05.206Z
updated_at: 2026-12-25T20:29:05.419Z
started_at: 2026-12-25T20:27:45.316Z
---
As specified in docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md, Implementation Plan.

## Notes

Status, 2026-12-25 20:30 UTC. The catalog carry-over is written and under test, not committed yet; it will be added to draft https://github.com/jlevy/metabrowser/pull/1236. A new format's store is seeded from the best older catalog on disk, which is never modified; a newer or damaged one is skipped; Reset saved data is not undone by a second seed. New module: builtin_plugins/github/provider_seed.py.

The same change also derives the format id only from inputs this repository owns, fails a test when a blob payload model changes without a version bump, and checks the reset's deadline against the lock wait.

Open question for its report: whether carrying pull request pages (blobs, Phase 6, mb-f6f6) is small enough to include. Without them those pages still need a refetch after an upgrade.
