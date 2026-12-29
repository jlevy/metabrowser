---
type: is
id: is-01mb1n7k8yt2038tye9jscvydz
title: Design-system loading gate, unified Issue/PR presentation, Events model, subsumption, and infinite-scrolling Activity feed
kind: epic
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
labels: []
dependencies: []
created_at: 2026-12-29T19:42:58.845Z
updated_at: 2026-12-29T19:55:09.252Z
---
Phase 0A: Eliminate inline status text ('Refreshing...', 'Fetching...', etc.) and upgrade test_loading_states.py to a TypeScript AST gate. Phase 0B: Unify Issue and Pull Request presentation across nav (avatar-only + comment tally right after avatar), overview, detail header/sticky bar, and events via shared entity-presentation.js. Phases 1-3: Upgrade /api/updates, Activity/Events tab, and Overview Recent Activity with verb-first taxonomy, deterministic R1-R6 subsumption with pre-collapsed Associated events disclosures, virtualized infinite scrolling with anchored_now and v2 multi-span cursors, and Tier-1 Overview highlights. Open decisions D1-D10 tracked in the plan spec.
