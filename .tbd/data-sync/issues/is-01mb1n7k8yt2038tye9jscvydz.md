---
type: is
id: is-01mb1n7k8yt2038tye9jscvydz
title: Design-system loading gate, unified Issue/PR presentation, Events model, subsumption, and infinite-scrolling Activity feed
kind: epic
status: closed
priority: 2
version: 26
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01mb1rb4ks45az8z4hx0f15cs4
  - is-01mb1rb57at0100b556rfgmvrw
  - is-01mb1rb5zmc9txc0p7nj0th1mv
  - is-01mb1rb6j9xp0j2mysz93b1b3m
  - is-01mb1rb76009d28pe103d8t68p
  - is-01mb1rb7s7t0ma4w5demfj0gd5
  - is-01mb1rb8d9s0zdwj42vx2e2hr5
  - is-01mb1rb90shybcbs8n1ejpqdd5
  - is-01mb1rb9qjzkszd1nhg5vm0t5c
  - is-01mb1rtfx2e9ex8bcmkwmcv012
  - is-01mb1sf1t5whs4w23j1yb17h9a
  - is-01mb1sj0qabahfzdeprjj0gayg
  - is-01mb1vkgytpj40byr3q63x0sn7
  - is-01mb1wr1g3zjst99qh4qhbkd50
  - is-01mb1y9b5tshcdm73dngpn4ewt
  - is-01mb22095g41gcwxjz3dgkrdkc
  - is-01mb220fzpz0th7mm1gez29qet
  - is-01mb220p39p2v2g504dqt3bayw
  - is-01mb220vm36kxpw3xhns44w1em
hold: null
hold_until: null
review: null
created_at: 2026-12-29T19:42:58.845Z
updated_at: 2026-12-30T01:38:29.781Z
started_at: 2026-12-29T20:37:26.972Z
closed_at: 2026-12-30T01:38:29.781Z
close_reason: "Merged in formal Stack #1307 (PRs #1304, #1305, #1306 -> b9be9fe)"
resolution: null
duplicate_of: null
---
Approved spec (D1-D10 resolved). Phase 0A: Strict shape-only loading states everywhere + TypeScript AST & HTML template gate in test_loading_states.py (zero allowlist) + upper-right purple checkmark on merged PR icon (gitMerge). Phase 0B: Unified Issue/PR presentation (entity-presentation.js) grounded in true Git/GitHub objects (compact nav avatar-only + [💬 N] after avatar, hide 0 in Nav/Overview/Sticky/Events, [💬 N comments] + breakdown tooltip on detail headers, semantic review verdicts, no raw review count). Phase 0C: Automatic scroll-driven pagination via shared mb.mountInfiniteScrollSentinel across Network Events dropdown/Event Log, /pulls, /issues, Issues sidebar, Contributors, Agent sessions, and Pulse Releases + static gate banning manual Show/Load more buttons on lists + top-level Principles 7-10 in docs/design-system.md. Phases 1-3: Structured verb-first Events model, R1-R6 subsumption with Associated events disclosures, auto-ungroup + Raw toggle, Comments + conditional Stacks chips, Activity (Y) default All window with virtualized infinite scrolling (anchored_now + v2 multi-span cursors), and 4-row Tier-1 Overview highlights.
