---
type: is
id: is-01mb6bwydz51qmabkv540t9qez
title: Promote Cycle Inspector to a dedicated Code Cycles section with dropdown cycle selector
kind: feature
status: in_progress
priority: 1
version: 3
delegate: antigravity-c7a72ff5@spud10
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
hold: null
hold_until: null
created_at: 2026-12-31T15:36:04.798Z
updated_at: 2026-12-31T16:43:54.087Z
started_at: 2026-12-31T16:43:54.086Z
---
Clicking the top 'N code cycles' button appeared to do nothing because cycleHost rendered far below the fold with no scroll/focus feedback, and a horizontal pill strip does not scale to many cycles. Promote Code Cycles to its own dedicated section with a compact mb.filterControls dropdown chooser for the cycle selector and clear jump/scroll behavior from the top badge and Spatial Review Notes.

## Notes

Root causes verified by Cycle Inspector UX Analyst: (1) cycleHost sits ~1,500-2,500px below the fold below Code River + Complexity Contours with no scrollIntoView/focus and zero visual active state on .ca-cycle-badge (and renderScopeMeta wiped button DOM dropping focus). (2) Truncation mismatch: totals.cycles/graph.cycles ran on full 2,110-file graph while cycle-inspector.js re-ran Tarjan on truncated 500-file subset, dropping cycles. (3) Horizontal layout:'joined' chip bar clipped with 8+ cycles; edges sorted alphabetically instead of loop/reciprocal priority. Design agreed with user: dedicated collapsible Code Cycles section below Complexity Contours using section-disclosure-trigger + heading-tally, mb.filterControls dropdown chooser (menuGroupHtml) for the cycle selector showing cycle size/subsystem/shortest-loop summary, top badge becomes an unmistakable jump trigger that expands & smoothly scrolls to the section (respecting prefers-reduced-motion), plus Contours active-cycle highlighting and full cycle preservation across truncation.
