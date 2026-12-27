---
type: is
id: is-01mapwyawphm420ptwr4y39xcb
title: "Cache isolation Phase 3: birth and seeding from an older catalog on disk"
kind: task
status: closed
priority: 1
version: 9
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappvjc20vbekjgag0p1wmgm
hold: null
hold_until: null
created_at: 2026-12-25T15:26:05.206Z
updated_at: 2026-12-27T15:41:51.928Z
started_at: 2026-12-25T20:27:45.316Z
closed_at: 2026-12-26T01:06:51.003Z
close_reason: Merged in https://github.com/jlevy/metabrowser/pull/1236
resolution: null
duplicate_of: null
---
As specified in docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md, Implementation Plan.

## Notes

Status, 2026-12-25 20:30 UTC. The catalog carry-over is committed and under test, in draft https://github.com/jlevy/metabrowser/pull/1236. A new format's store is seeded from the best older catalog on disk, which is never modified; a newer or damaged one is skipped; Reset saved data is not undone by a second seed. New module: builtin_plugins/github/provider_seed.py.

The same change also derives the format id only from inputs this repository owns, fails a test when a blob payload model changes without a version bump, and checks the reset's deadline against the lock wait.

Open question for its report: whether carrying pull request pages (blobs, Phase 6, mb-f6f6) is small enough to include. Without them those pages still need a refetch after an upgrade.

First independent review (of 72226bd4e, 2026-12-25): no path writes, blocks, or deletes another build's data; ten mutations all caught. Fixed since, at c0c914cee:
- F1 (must): catalog plus WAL over 64 MiB is refused and the first write bears an empty store. A stopped `metab serve` always leaves a WAL, on every build.
- F2: a read-only cache or a full disk shows nothing saved, where main shows it. Decision: read the best candidate's catalog in place.
- F3: a candidate that never becomes readable blocks every write until Reset. Decision: refuse it after a bounded number of unchanged attempts.
- F5: only the first 32 stores in directory order are looked at. F8: the payload carry stops at the first one over the byte bound. F7: no test had a store with a WAL.
Accepted: past 2,048 payloads, about the 400 most recently seen pull requests keep their pages offline; a Reset in a released build does not reach this build's store.
Not checked: macOS, real GitHub, real v0.16 and v0.17 builds, mirrors, catalogs near 512 MiB.
The issues stack changes the catalog schema in 22 shared files. If it lands first it upgrades pulls/ in place and this build would begin empty, so this should land first.

2026-12-26: all of F1, F2, F3, F5, F7, F8 are done and pushed; a second review of 72226bd4e..0d8335c5f is running. Also fixed: a journal left by a crashed v0.12 to v0.17 writer, and GitHub requests made for a store that cannot be written. Accepted limits are in the plan ("What an Upgrade Still Loses") and the PR body.
