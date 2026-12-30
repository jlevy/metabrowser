---
type: is
id: is-01mb2at0bj6pybcb759qf5eaae
title: Unify PR and Issue row conventions across Activity, Overview, Nav, and Detail and codify in design-system.md
kind: task
status: closed
priority: 1
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-30T02:00:02.160Z
updated_at: 2026-12-30T03:18:50.009Z
started_at: 2026-12-30T02:00:18.608Z
closed_at: 2026-12-30T03:18:50.009Z
close_reason: "Merged in PR #1309"
resolution: null
duplicate_of: null
---
Activity tab and Pulse highlights put PR/Issue numbers (#N) at the front in muted gray instead of following the canonical PR/Issue presentation convention (title first, #N bold dark var(--text) at --pull-number-weight right-aligned where rows right-align numbers, shared comment tally alignment). Unify PR/Issue rendering across Nav, Overview (/pulls, /issues), Activity tab, Overview highlights, and Detail pages, and codify the single cross-surface rule explicitly in docs/design-system.md with tests.
