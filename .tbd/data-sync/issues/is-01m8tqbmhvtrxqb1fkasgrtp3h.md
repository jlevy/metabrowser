---
type: is
id: is-01m8tqbmhvtrxqb1fkasgrtp3h
title: "Metabrowser CLI: audit and clean the repository cache"
kind: feature
status: in_progress
priority: 2
version: 10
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
created_at: 2026-12-02T06:34:03.706Z
updated_at: 2026-12-02T21:17:45.735Z
started_at: 2026-12-02T06:55:20.207Z
---
Implement the reviewed local cache inventory and explicit cleanup workflow, retain safe behavior with active or older clients, and ship end-to-end CLI goldens plus low-disk guidance in the Metabrowser skill.

## Notes

Cache implementation and follow-ups are committed on codex/cache-cleanup-cli at cbce47c0a27c65238af3eeefc67965b418a611e9. Astra reviewed deletion safety, locking, interruption and retry, and performance. The isolated CLI smoke preserved Recent and reacquired the mirror from the saved URL. Local pre-push verification is being retried after fixture worker timeouts. Publish the guided PR only after the branch push succeeds. The live cache has only had a read-only inventory.
