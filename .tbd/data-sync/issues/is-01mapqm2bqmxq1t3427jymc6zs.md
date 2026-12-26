---
type: is
id: is-01mapqm2bqmxq1t3427jymc6zs
title: "Phase 3: Resource-split GitHub budget, lane-scheduled NetworkSlots, HTTP caching, and complete online-to-offline warming (A2, A4)"
kind: feature
status: open
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
created_at: 2026-12-25T13:53:05.910Z
updated_at: 2026-12-25T19:09:21.252Z
---
Split gh_budget into separate REST core and GraphQL rolling ceilings with headroom-adaptive speculative budgets and cost-based (non-304) prefetch accounting; schedule primary NetworkSlots by gh_lanes priority and separate slow Git transfers from interactive API slots; remove per-page active_account() in pull_files_refresh (R11). Fix HTTP caching across pinned Git revision routes, /api/kpress/render, and GitHub GET routes (R27) and stop redundant state.yml rewrites on repeated offline failures (R26). Include PullStatus/PullChecks on top prefetched PRs, split POST pull-timeline into cache-only GET + coordinator job + prefetch (R23), prefetch visible stack member records and labels.json, add bounded local avatar proxy (closing test_github_drawn_from_disk GAPS), unify client keeps including stack-page.js and view=types (R28), and replace tight 200ms/250ms/1s polling with SSE push.
