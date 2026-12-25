---
type: is
id: is-01mapqm184e41mhntvvhwejk3h
title: "Phase 1: Shared ConnectivityCoordinator, pre-connect bounds, sleep/wake recovery, SSE watchdog, and --offline mode (A1, A3, A5)"
kind: feature
status: open
priority: 1
version: 4
labels: []
dependencies:
  - type: blocks
    target: is-01mapqm1sq5k34ktgfvbg0setr
  - type: blocks
    target: is-01mapqm2bqmxq1t3427jymc6zs
  - type: blocks
    target: is-01mapqm2x2eb9hh87xxhy3rj4p
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
created_at: 2026-12-25T13:53:04.771Z
updated_at: 2026-12-25T13:53:06.465Z
---
Introduce process-wide ConnectivityCoordinator (built on generalized network_cause.probe with ALL_PROXY parity) with wall-clock + sleep-wake drift timers (R7), half-open single-canary recovery, jittered exponential backoff (R25, R34), immediate global wake on reconnect across all 14 server subsystems (including Pulse/Activity/Releases/Contributors), POST /api/source/connectivity hint route, and explicit --offline / METABROWSER_OFFLINE=1 mode. Enforce pre-connect reachability gates and lock-free cross-process waits on StoreTurn/NetworkSlots (A3, R10, R21). Add bounded idempotent transient retries in gh.py, fix gh_budget.py locking and shared persisted rate holds (R29, R34). Add named SSE heartbeat + client silence watchdog (R24), tiered withRequestDeadline across all fetch paths (R18), and centralized connectivity/visibility/deadline handling in the 9 shared Pulse/Activity projections (R32).
