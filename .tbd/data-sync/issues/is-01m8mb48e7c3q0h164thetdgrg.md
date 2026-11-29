---
type: is
id: is-01m8mb48e7c3q0h164thetdgrg
title: Make expand and collapse motion consistent across Metabrowser
kind: bug
status: in_progress
priority: 2
version: 4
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
updated_at: 2026-11-29T21:33:06.005Z
started_at: 2026-11-29T19:05:25.736Z
---
Audit expandable disclosures in core and built-in plugins against the design-system motion conventions, beginning with Structured Values and Tree. Use shared motion and reduced-motion behavior while preserving semantic layout, focus, and capacity for large interactive views. Keep separate from native maximize fix.
