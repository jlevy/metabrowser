---
type: is
id: is-01mb44eb3p2wevhdemn5gy8h7r
title: "Spec: Standalone Table Platform and SoftSchema Layering Overhaul"
kind: epic
status: closed
priority: 1
version: 20
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01mb44ec744sfnpcwvat63q928
  - is-01mb44ecyte97mqsr9vrk0ceza
  - is-01mb44edr2sez17asm2tw2ag0q
  - is-01mb44eevh85fy6p4j6pqgzqt0
  - is-01mb44efnj30b92e6hdee44hms
  - is-01mb44eg9mw5phbt7cd12w61k5
  - is-01mb44egxbffxd8gtan4ptecdb
  - is-01mb44ehj6s4c8x6sm4jvae5r2
  - is-01mb44ej673ceb2k2d1628w3ef
  - is-01mb44ejtq1fxt93k09w1y72d2
  - is-01mb49x3ed8dvf7n2xd7v9vapy
  - is-01mb4jkqggrj65wf9k6z8nsaqq
  - is-01mb4yhtarbjvkee0scd6tw7rp
  - is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
review: null
created_at: 2026-12-30T18:47:17.364Z
updated_at: 2027-01-01T01:03:17.144Z
started_at: 2026-12-30T18:47:26.217Z
closed_at: 2027-01-01T01:03:17.144Z
close_reason: "All planned phases merged to main (#1332, #1342, #1353, #1352, #1355, #1363; Stack #1364 tip 18b10aae8)"
resolution: null
duplicate_of: null
---
Four-phase overhaul separating Metabrowser's standalone tabular data platform (table, delimited, structured, jsonl, sqlite, fsqlite) cleanly underneath the optional softschema plugin, with disciplined zero-interference performance, demand-driven loading, browser retention, and three-tier cache invalidation.

## Notes

Phase 1 landed (#1332). Phase 2 open in PR #1342 (mb-e2bf, mb-equw, mb-1sbb, mb-hs06, mb-87vw).
