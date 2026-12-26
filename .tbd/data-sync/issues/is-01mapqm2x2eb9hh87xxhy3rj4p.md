---
type: is
id: is-01mapqm2x2eb9hh87xxhy3rj4p
title: "Phase 4: Native macOS app NWPathMonitor/wake/mirror-session restore and CLI offline continuity (A7, R22, R30-R31)"
kind: feature
status: open
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
created_at: 2026-12-25T13:53:06.465Z
updated_at: 2026-12-25T19:09:21.641Z
---
Add NWPathMonitor (including Low Data Mode isConstrained) and NSWorkspace.didWakeNotification in apps/macos/ pushing POST /api/source/connectivity and auto-retrying .network failures; persist cached mirror windows in session.json; decouple cached mirrors from cold clones on repositoryLaunchGate (R22) and add O(1) RepositoryCache lookup (R30). Make CLI serve mode non-blocking for uncached PR URLs (R22), make metab --doctor offline-safe with neutral info reporting in Check Setup (R30), add native offline error view + Reload button to WebPane (R30), and close low-severity cause/polish items (R31).
