---
type: is
id: is-01mb9kc979rwrpceey8wjfmdmt
title: Respect reachable probe and require confirmation before flipping host offline (connectivity.py, gh.py)
kind: bug
status: closed
priority: 1
version: 2
labels: []
dependencies: []
parent_id: is-01mb9kc18h4y42dmy02w3wzfzr
review: null
created_at: 2027-01-01T21:44:30.674Z
updated_at: 2027-01-02T00:30:00.357Z
closed_at: 2027-01-02T00:30:00.357Z
close_reason: "Merged in PR #1428 (Stack #1434)"
resolution: null
duplicate_of: null
---
In ConnectivityCoordinator.record_failure() (src/metabrowser/connectivity.py:553-563) and gh.py:482, a fresh reachable TCP probe (api.github.com:443 reachable in 55ms) is ignored because record_failure falls through to TRANSPORT_CAUSES -> offline on consecutive_failures == 1. Route probe cleanly, treat a transport timeout contradicted by a reachable probe as degraded (amber) rather than offline (red), and require a failed probe or >=2 consecutive failures before declaring a host offline.
