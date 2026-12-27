---
type: is
id: is-01mapqm2x2eb9hh87xxhy3rj4p
title: "Phase 4: Native macOS app NWPathMonitor/wake/mirror-session restore and CLI offline continuity (A7, R22, R30-R31)"
kind: feature
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1244
    at: 2026-12-26T10:40:09.114Z
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-25T13:53:06.465Z
updated_at: 2026-12-27T12:45:08.723Z
started_at: 2026-12-26T05:42:53.998Z
closed_at: 2026-12-27T12:45:08.723Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Add NWPathMonitor (including Low Data Mode isConstrained) and NSWorkspace.didWakeNotification in apps/macos/ pushing POST /api/source/connectivity and auto-retrying .network failures; persist cached mirror windows in session.json; decouple cached mirrors from cold clones on repositoryLaunchGate (R22) and add O(1) RepositoryCache lookup (R30). Make CLI serve mode non-blocking for uncached PR URLs (R22), make metab --doctor offline-safe with neutral info reporting in Check Setup (R30), add native offline error view + Reload button to WebPane (R30), and close low-severity cause/polish items (R31).

## Notes

Implemented on branch oo-06-macos-and-cli-continuity -> PR #1244 (Stack #1245, layer 7/7, carries stack-review guide). CI (ci-ok) green, make macos-test green, and guided-review + stack-review verified ready; awaiting human review and merge.
