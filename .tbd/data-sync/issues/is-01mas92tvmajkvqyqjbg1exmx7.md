---
type: is
id: is-01mas92tvmajkvqyqjbg1exmx7
title: Fix Work Offline synthetic failures and 30s stuck-offline recovery lag
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-26T13:36:44.339Z
updated_at: 2026-12-27T12:45:08.625Z
started_at: 2026-12-26T13:37:04.211Z
closed_at: 2026-12-27T12:45:08.625Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Root cause traced in live JSONL event log: (1) While manual_offline=True, browser pollers (pull-page.js, pulls-panel.js) still poll pull-refresh/pulls-refresh every 5-10s because they only check navigator.onLine, and server jobs (ServedPull._probe, ListProbe._run, MirrorSession._pull_job) start during manual_offline and record synthetic network_error/network_unreachable failures into last_probe_outcome, _probe_failed, and pull.last; (2) Turning manual_offline=False bumps ConnectivityCoordinator.recovery_epoch/recovered_at but emits kind='manual_offline' instead of waking/clearing subsystem probe failure latches, and health_summary()/_mirror_subsystem()/_checkout_store_subsystem() ignore coord.recovered_at, leaving Cloud Status stuck Offline for 30-60s until the next background backoff expires. Fix structurally across all server refresh/probe entrypoints, health aggregators, and browser Plane B online() gating + manual_offline recovery fan-out.
