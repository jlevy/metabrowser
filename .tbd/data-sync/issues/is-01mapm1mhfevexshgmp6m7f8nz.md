---
type: is
id: is-01mapm1mhfevexshgmp6m7f8nz
title: Style only the duration in relative ages ("45m ago") with freshness ink/weight and keep "ago" in surrounding text style
kind: task
status: in_progress
priority: 2
version: 3
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-25T12:50:36.206Z
updated_at: 2026-12-25T13:44:10.549Z
started_at: 2026-12-25T12:50:37.006Z
---
Encode the prominence-matches-significance principle in docs/design-system.md ("Age") and enforce it by construction in static/formatters.js, static/plugin-sdk-views.js, and static/styles.css: in relative ages with an affix (45m ago, in 2h), wrap only the duration (45m, 2h) in <span data-age-value> so only the duration gets the freshness color, recent bold weight, and tabular numerals, while " ago" / "in " inherits the surrounding text color and regular weight (typically --muted), matching compact ages (45m) in dense navigation.

## Notes

PR #1228 (Stack #1230 layer 1/3, branch stack/ui-p1-age-ago-prominence, commit 6f657bbd6). Verified locally: make format + make lint-check passed, goldens passed, Chrome header tests passed (19/19). Guided review YAML attached. Next: wait for CI green and merge Stack #1230.
