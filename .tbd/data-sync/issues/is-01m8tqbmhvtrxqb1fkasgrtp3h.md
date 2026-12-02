---
type: is
id: is-01m8tqbmhvtrxqb1fkasgrtp3h
title: "Metabrowser CLI: audit and clean the repository cache"
kind: feature
status: closed
priority: 2
version: 12
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1018
    at: 2026-12-02T20:34:45.051Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m10vgv018nef5svd0kb54gv9
child_order_hints:
  - is-01m8w1zsrwqb0cw1pdpb3x444f
  - is-01m8w2d9qaa6g5h04apncxgj99
  - is-01m8w2hmwtc63cyynpvvfneb0m
  - is-01m8w81m04h9f11he92pqzc3aw
  - is-01m8w98e2zty4rtfsgmjfmc75r
  - is-01m8w9xqwd8s9v5qm2p9v6pc84
hold: null
hold_until: null
review: null
created_at: 2026-12-02T06:34:03.706Z
updated_at: 2026-12-02T22:00:58.368Z
started_at: 2026-12-02T06:55:20.207Z
closed_at: 2026-12-02T22:00:58.368Z
close_reason: "Merged in Metabrowser PR #1018 at 7f865264692a5207ecdf0bdc6390e5f64df201c2 after the guided review and exact CLI and macOS checks passed."
resolution: null
duplicate_of: null
---
Implement the reviewed local cache inventory and explicit cleanup workflow, retain safe behavior with active or older clients, and ship end-to-end CLI goldens plus low-disk guidance in the Metabrowser skill.

## Notes

Guided pull request #1018 contains the cache implementation and follow-ups.
Astra reviewed deletion safety, locking, interruption, retry, and performance.
All six guide steps were validated through the CLI. The isolated CLI smoke
preserved Recent and reacquired the mirror from the saved URL.

The f04-capable development CLI opened the existing cache. The upgrade
guidance is covered by the CLI transcript and Doctor tests. The root-kind
Chrome test, which accidentally advanced the live cache, now uses its own
fixture cache. The fixed test left a disposable f03 cache unchanged.

The live cleanup preview reported about 5.9 GiB of cache data. The browser
session opened for user review retains a cache-use lease.
