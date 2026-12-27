---
type: is
id: is-01mapqm04jpeffx16svs2jkqkh
title: "Phase 0A: Lightweight three-chokepoint fault-injection and online/offline simulation harness (A8)"
kind: feature
status: closed
priority: 1
version: 8
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1238
    at: 2026-12-26T10:40:07.008Z
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mapqm0pvrvd8nfce5rqyveey
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-25T13:53:03.633Z
updated_at: 2026-12-27T12:45:08.644Z
started_at: 2026-12-25T19:07:00.524Z
closed_at: 2026-12-27T12:45:08.644Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Build a tight, clean, fast, strictly test-scoped three-layer fault-injection and simulation harness with zero external daemons or production overhead: (1) Python FaultInjector at the three existing network chokepoints (git/process.py ACQUISITION_POLICY, builtin_plugins/github/gh.py, network_cause.py probe) supporting online, offline, github_down(502/503), accelerated blackhole timeouts, flaky(n), rate_limited, slow_bandwidth, sleep_wake clock jump, and mid-session transitions; (2) sub-second browserless JS two-plane scenario runner in tests/dom/connectivity-scenario.js driving real production shell/GitHub/Pulse controllers; (3) one fast headless Chrome E2E scenario module pairing CDP Network.emulateNetworkConditions (Plane A) with server FaultInjector (Plane B).

## Notes

Implemented on branch oo-01-plan-and-harness -> PR #1238 (Stack #1245, layer 2/7). CI (ci-ok) green and guided-review verified ready; awaiting human review and merge.
