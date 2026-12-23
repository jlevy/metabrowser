---
type: is
id: is-01mah8ggtjfnjwm7xhtakrx6ng
title: Rich per-commit stacked bars (add/del/merge) with PR and PR-stack hierarchy grouping
kind: feature
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
created_at: 2026-12-23T10:52:48.848Z
updated_at: 2026-12-23T10:52:48.848Z
---
Upgrade commit activity timelines from flat blue bars to high-information stacked visualizations: (1) measure per-commit churn / numstat cost across small, medium (jlevy/metabrowser), and large repos per AGENTS.md 'Measure before bounding'; (2) render each commit as a stacked segment with green/red line addition/removal proportions so volume and add/delete trends are visible at a glance; (3) style merge commits distinctly using the design-system purple token; (4) where GitHub PRs and PR stacks are present in catalog.sqlite3, group commits hierarchically into PRs and PR stacks (commits -> PRs -> PR stacks) with clean hover/drill-down.
