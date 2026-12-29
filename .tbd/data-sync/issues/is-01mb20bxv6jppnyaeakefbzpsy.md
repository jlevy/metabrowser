---
type: is
id: is-01mb20bxv6jppnyaeakefbzpsy
title: Unify tally formatting across tabs, choosers, chips, and summaries (spacing, size, weight, color, and bullet separators)
kind: task
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
created_at: 2026-12-29T22:57:35.077Z
updated_at: 2026-12-29T22:57:35.077Z
---
Harmonize inline tallies across tabs, segmented choosers/selectors (e.g. Pulls nav Open/Closed/All vs Overview tabs), filter chips, and count summaries, document the contract in docs/design-system.md, and enforce it with static/Chrome tests: (1) consistent spacing, font size, and numeral weight across every tally role (avoid subtly different weights across tabs vs choosers vs summaries); (2) consistent color and active-state rules (e.g. inactive items muted; active tab bolds/darkens the label while keeping the tally muted; selectors match weight and color consistently rather than varying color ad hoc); (3) use bullets (·) strictly to separate distinct items or multiple tallies (e.g. '1,201 pull requests · 27 open'), never between a single label and its own count (e.g. 'All 147').
