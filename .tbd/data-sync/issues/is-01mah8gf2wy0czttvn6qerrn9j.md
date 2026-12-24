---
type: is
id: is-01mah8gf2wy0czttvn6qerrn9j
title: Consolidate Overview Repository Pulse widgets with Activity and Contributors
kind: feature
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mah8ggtjfnjwm7xhtakrx6ng
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
hold: null
hold_until: null
review: null
created_at: 2026-12-23T10:52:47.065Z
updated_at: 2026-12-24T21:53:05.938Z
started_at: 2026-12-23T20:19:27.122Z
closed_at: 2026-12-24T21:53:05.938Z
close_reason: "Merged to main via Formal Stack #1147 PR #1163 (7af4e7a97)"
resolution: null
duplicate_of: null
---
Enforce two core visual-system principles: (1) every section on Overview (O) is a briefer, collapsible selection of items from its peer detail tabs (Activity Y, Contributors C, Commits H, Pulls P, Issues I, Treemap M / Files F) using the exact same shared visual components and tokens so key info sits concisely above the fold with README immediately below; (2) judicious container-responsive horizontal spread matching File Overview (side-by-side complementary panels on wide panes via @container breakpoints—Overview About in aligned 15rem right rail + 2-col Contributors|Activity digest, Activity KPI row + side-by-side cadence|weekday charts + 2-col Branches|Tags, Contributors directory|profile split—stacking cleanly on narrow panes). Extract shared on-demand folder widget modules (pulse-kpi-strip.js, pulse-timeline-chart.js, pulse-digest-rows.js) and refactor repo-pulse-panel.js to reuse Activity's clean KPI tally boxes, timeframe/unit-labeled timeline, and normalized Top Contributors & Recent Activity rows (~250-290px total, preserving wide-band 15rem rail and RP-1).
