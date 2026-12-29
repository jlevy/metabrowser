---
type: is
id: is-01mb1n7k8yt2038tye9jscvydz
title: Design-system loading gate, unified Issue/PR presentation, Events model, subsumption, and infinite-scrolling Activity feed
kind: epic
status: open
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
labels: []
dependencies: []
created_at: 2026-12-29T19:42:58.845Z
updated_at: 2026-12-29T20:28:07.181Z
---
Approved spec (D1-D10 resolved). Phase 0A: Strict shape-only loading states everywhere + TypeScript AST & HTML template gate in test_loading_states.py (zero allowlist) + upper-right purple checkmark on merged PR icon (gitMerge). Phase 0B: Unified Issue/PR presentation (entity-presentation.js) grounded in true Git/GitHub objects (compact nav avatar-only + [💬 N] after avatar, hide 0 in Nav/Overview/Sticky/Events, [💬 N comments] + breakdown tooltip on detail headers, semantic review verdicts, no raw review count). Phase 0C: Automatic scroll-driven pagination via shared mb.mountInfiniteScrollSentinel across Network Events dropdown/Event Log, /pulls, /issues, Issues sidebar, Contributors, Agent sessions, and Pulse Releases + static gate banning manual Show/Load more buttons on lists + top-level Principles 7-10 in docs/design-system.md. Phases 1-3: Structured verb-first Events model, R1-R6 subsumption with Associated events disclosures, auto-ungroup + Raw toggle, Comments + conditional Stacks chips, Activity (Y) default All window with virtualized infinite scrolling (anchored_now + v2 multi-span cursors), and 4-row Tier-1 Overview highlights.
