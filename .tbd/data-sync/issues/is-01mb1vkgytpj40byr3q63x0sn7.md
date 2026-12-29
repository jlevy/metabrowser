---
type: is
id: is-01mb1vkgytpj40byr3q63x0sn7
title: "Phase 0A-6: Prevent section-heading + trailing action link overlap by construction (Overview RELEASES / All releases)"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01mb1n7k8yt2038tye9jscvydz
hold: null
hold_until: null
created_at: 2026-12-29T21:34:21.145Z
updated_at: 2026-12-29T21:35:50.307Z
started_at: 2026-12-29T21:35:50.305Z
---
On Repository Overview, 'RELEASES · 10 Total' and its trailing 'All releases' link truncate and overlap on narrow columns. Inspect repo-pulse-panel.js + pulse.css and every sibling heading-with-trailing-action pattern across the app; fix by construction (flex-wrap / min-width:0 / non-overlapping layout where heading title+tally and trailing action link can never collide or clip into each other) and add a Chrome/CSS layout invariant test.
