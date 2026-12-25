---
type: is
id: is-01mapqm1sq5k34ktgfvbg0setr
title: "Phase 2: Unified GET /api/health endpoint and Refresh button green/yellow/offline indicator with hover details (A6, R9)"
kind: feature
status: open
priority: 1
version: 1
labels: []
dependencies: []
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
created_at: 2026-12-25T13:53:05.334Z
updated_at: 2026-12-25T13:53:05.334Z
---
Add memory-only, ETag-validated GET /api/health (and SSE health.update) with consumer-agnostic RepositoryProvider.health_summary hook, CheckoutStore pre-adoption status, and probe failure telemetry (R9). Build createHealthMonitor in shell-tools (0 bytes added to eager startup bundle) with direct registration from server/SSE, source, pulls, pull-page, stack-page, and Pulse/Activity/Contributors/Overview views. Add non-color-redundant 6px corner status pip on #nav-refresh (green solid dot, yellow warning shape, hollow ring for Plane B offline with local cache, hollow slashed ring for Plane A server unreachable), verified dark/light OKLCH contrast, structured .tip-name/.tip-detail hover tooltip via MetabrowserTooltip.show, offline-probe click behavior, parity registry row, browserless session, Chrome contrast check, and goldens.
