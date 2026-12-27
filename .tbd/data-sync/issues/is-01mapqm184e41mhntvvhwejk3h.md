---
type: is
id: is-01mapqm184e41mhntvvhwejk3h
title: "Phase 1: Shared ConnectivityCoordinator, pre-connect bounds, sleep/wake recovery, SSE watchdog, and --offline mode (A1, A3, A5)"
kind: feature
status: closed
priority: 1
version: 10
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1241
    at: 2026-12-26T10:40:07.712Z
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mapqm1sq5k34ktgfvbg0setr
  - type: blocks
    target: is-01mapqm2bqmxq1t3427jymc6zs
  - type: blocks
    target: is-01mapqm2x2eb9hh87xxhy3rj4p
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-25T13:53:04.771Z
updated_at: 2026-12-27T12:45:08.651Z
started_at: 2026-12-25T20:10:33.028Z
closed_at: 2026-12-27T12:45:08.651Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Introduce process-wide ConnectivityCoordinator (built on generalized network_cause.probe with ALL_PROXY parity) with wall-clock + sleep-wake drift timers (R7), half-open single-canary recovery, jittered exponential backoff (R25, R34), immediate global wake on reconnect across all 14 server subsystems (including Pulse/Activity/Releases/Contributors), POST /api/source/connectivity hint route, and explicit --offline / METABROWSER_OFFLINE=1 mode. Enforce pre-connect reachability gates and lock-free cross-process waits on StoreTurn/NetworkSlots (A3, R10, R21). Add bounded idempotent transient retries in gh.py, fix gh_budget.py locking and shared persisted rate holds (R29, R34). Add named SSE heartbeat + client silence watchdog (R24), tiered withRequestDeadline across all fetch paths (R18), and centralized connectivity/visibility/deadline handling in the 9 shared Pulse/Activity projections (R32).

## Notes

Implemented on branch oo-03-connectivity-and-sse -> PR #1241 (Stack #1245, layer 4/7). CI (ci-ok) green and guided-review verified ready; awaiting human review and merge.
