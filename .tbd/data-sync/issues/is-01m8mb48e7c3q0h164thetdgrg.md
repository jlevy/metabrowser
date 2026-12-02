---
type: is
id: is-01m8mb48e7c3q0h164thetdgrg
title: Make expand and collapse motion consistent across Metabrowser
kind: bug
status: closed
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/963
    at: 2026-11-29T19:53:54.465Z
delegate: codex@spud10.local
labels:
  - design-system
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-29T19:04:52.422Z
updated_at: 2026-11-29T22:25:46.672Z
started_at: 2026-11-29T19:05:25.736Z
closed_at: 2026-11-29T22:25:46.669Z
close_reason: "Merged #963 at 499963e589cda9f9733c0271f5ebabce30d45d18 after Astra exact-head Review D, full make verify, and exact CI."
resolution: null
duplicate_of: null
---
Audit expandable disclosures in core and built-in plugins against the design-system motion conventions, beginning with Structured Values and Tree. Use shared motion and reduced-motion behavior while preserving semantic layout, focus, and capacity for large interactive views. Keep separate from native maximize fix.
