---
type: is
id: is-01mba8ekbr92ftyadj3ap6kqze
title: Off-loop large-body gzip, pre-gzipped single-flight /api/catalog, and scan-time refetch damping
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1462
    at: 2027-01-02T05:34:23.031Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01m8cs8jdw8yh0hvdy6449jm9j
hold: null
hold_until: null
created_at: 2027-01-02T03:52:46.710Z
updated_at: 2027-01-02T05:34:23.040Z
started_at: 2027-01-02T03:52:56.158Z
---
Eliminate 1-17 s main asyncio event-loop freezes on large roots: offload large-body TimedGZipMiddleware compression to asyncio.to_thread, add single-flight coalescing and pre-gzipped ETag body caching on /api/catalog, and damp scan-time continuity refetch storms in static/catalog-feed.js.
