---
type: is
id: is-01mayyj2m0qcanz37xvyr9mnst
title: "Selection widgets: revert accented cell borders, guarantee zero text/weight shift, and add monochrome-accessible selection cue (with configurable check)"
kind: task
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-28T18:28:16.127Z
updated_at: 2026-12-28T18:28:40.743Z
started_at: 2026-12-28T18:28:40.743Z
---
Follow-up to mb-1irt based on live review: accented borders on selected cells in joined segmented controls are visually distracting. Restore neutral borders/dividers on selected cells, eliminate horizontal text/letter-spacing shift when selecting items (replace unreserved font-weight change with constant weight or zero-shift width reservation), add an accessible non-color selection indicator (budgeted-space small check, on by default with an option to toggle/compare, plus evaluate compact zero-width-cost best practices like subtle bottom bar or elevated pill-in-track for narrow nav columns), and codify all rules in docs/design-system.md.
