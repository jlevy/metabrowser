---
type: is
id: is-01mb9534b8ytemnmp8kasf9qwj
title: Eliminate GIL/event-loop starvation during background indexing and make Agents navigation instant with client/server caching
kind: bug
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1413
    at: 2027-01-01T19:48:09.198Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
hold: null
hold_until: null
created_at: 2027-01-01T17:34:50.727Z
updated_at: 2027-01-01T19:48:09.199Z
started_at: 2027-01-01T17:38:42.923Z
---
Measured on live ~/.gemini/antigravity (165,693 files, 2,380 sessions, 1.59 GB): (1) usage_history.py Scheduler.run() and catalog.py run tight unpaced Python JSONL parsing loops that starve the GIL/event loop until /api/tree?depth=0 stalls up to 33,206 ms and /api/health stalls 28,418 ms; (2) continuous writes inside active agent homes trigger repeated /api/tree?depth=0 and 1.76 MB /api/catalog storms (2.5-5.5s each); (3) usage?range=live (729-3,709 ms) re-reads up to 16x512 KiB whenever an active transcript grows instead of incrementally tailing from the last byte offset/WAL; (4) home.js and usage-state.js discard all client state on navigation so returning to /view/ paints blank dashes and refetches 4 routes cold. Fix: cooperative pacing + foreground-request preemption for background workers, incremental live tailing, debounced/coalesced tree+catalog invalidations on active agent homes, and stale-while-revalidate client snapshot caching so navigation is instant (<16ms paint) with quiet background refresh.
