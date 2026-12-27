---
type: is
id: is-01maw4cwfz0azf9h3hgyjz5d3a
title: "Design system: standardize all chart and legend color swatches to squares"
kind: task
status: closed
priority: 2
version: 6
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01maw62kt7wxv5ezc2k7hkj1kd
  - is-01maw62mzccvcsmfgm76nw9vkm
  - is-01maw62p8gmmvzjm59w6tfc5z0
review: null
created_at: 2026-12-27T16:12:34.174Z
updated_at: 2026-12-27T23:31:59.196Z
closed_at: 2026-12-27T23:01:15.835Z
close_reason: "Merged PR #1263 into main"
resolution: null
duplicate_of: null
---
Standardize all data-series, chart, and legend color swatches across the design system and app to square swatches (e.g. --swatch-radius: var(--radius-xs) / 2px) instead of mixing circles (Overview/Pulse Added/Removed/Merge .pulse-commit-swatch, File Overview .file-type-summary-legend-swatch, etc.) with squares (.network-status-swatch). Audit every CSS/JS/SVG chart & legend swatch across static/ and builtin_plugins/, preserve semantic circular status indicators/avatars/close buttons where circles are intentional, document the rule in docs/design-system.md, and enforce it by construction with an invariant test in tests/test_design_vocabulary.py.
